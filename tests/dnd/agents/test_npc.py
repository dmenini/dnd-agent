import asyncio
import logging
from collections.abc import Callable

import pytest
from pydantic import ValidationError

from dnd.agents import BasicPolicy, Controller, NpcController, Persona, PlannerError, PlanReport, TurnPlan
from dnd.agents.candidates import candidate_cells
from dnd.agents.npc import _match
from dnd.agents.plan import AttackStep, CastStep, EndTurnStep, MoveStep, SimpleStep, UseStep
from dnd.content import Cell, ContentDB
from dnd.engine import apply, load_game, new_game, party_view, save_game
from dnd.engine.choices import (
    AimChoice,
    AttackChoice,
    AttackOption,
    CastChoice,
    Choice,
    MoveChoice,
    OpportunityAttackChoice,
    OptionCost,
    PendingChoice,
    SimpleChoice,
    SimpleOption,
    SummonAttackChoice,
    SummonMoveChoice,
    UseChoice,
    UseOption,
)
from dnd.engine.events import DamageDealt, Event
from dnd.engine.options import turn_options
from dnd.engine.state import ActiveCondition, GameState
from dnd.engine.view import PartyView
from dnd.server.session import Step, run_session
from tests.dnd.conftest import SPELL_ID, Summoner

Arena = Callable[..., tuple[GameState, list[Event]]]

ROWS = ["############", "#..........#", "#..........#", "#..........#", "############"]
HERO_FIRST = [20, 1]
WOLF_FIRST = [1, 20]
FAR = [("a", "aria", "character", "aria", (1, 2)), ("b", "wolf", "monster", "wolf", (6, 2))]
ADJACENT = [("a", "aria", "character", "aria", (3, 2)), ("b", "wolf", "monster", "wolf", (4, 2))]
PERSONA = Persona(name="Wolf", tactics="Bite the weakest.")
BITE = AttackStep(attack="bite", target="aria")
END = SimpleChoice(type="end_turn")


def _validation_error() -> ValidationError:
    try:
        TurnPlan.model_validate({})
    except ValidationError as error:
        return error
    msg = "expected a validation error"
    raise AssertionError(msg)


class _FakePlanner:
    """Returns the scripted plans or raises the scripted exceptions in order, recording every brief."""

    def __init__(self, responses: list[TurnPlan | Exception]) -> None:
        self.responses = list(responses)
        self.briefs: list[str] = []

    async def plan(self, brief: str) -> TurnPlan:
        self.briefs.append(brief)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


class _ConstantPlanner:
    def __init__(self, plan: TurnPlan) -> None:
        self.turn_plan = plan
        self.calls = 0

    async def plan(self, brief: str) -> TurnPlan:
        self.calls += 1
        return self.turn_plan


class _SlowPlanner:
    async def plan(self, brief: str) -> TurnPlan:
        await asyncio.sleep(1)
        return TurnPlan(steps=[EndTurnStep()], narration="")


def _plan(
    *steps: MoveStep | AttackStep | CastStep | SimpleStep | EndTurnStep, narration: str = "", intent: str = ""
) -> TurnPlan:
    return TurnPlan(steps=list(steps), narration=narration, intent=intent)


def _wolf_turn(state: GameState) -> tuple[PartyView, PendingChoice]:
    assert state.pending is not None
    assert state.pending.actor == "wolf"
    return party_view(state, "b"), state.pending


async def _basic(view: PartyView, pending: PendingChoice) -> Choice:
    return await BasicPolicy().choose(view, pending)


@pytest.mark.asyncio
async def test_plan_steps_map_to_choices(arena: Arena) -> None:
    state, _ = arena(ROWS, FAR, forced_rolls=WOLF_FIRST)
    planner = _FakePlanner([_plan(MoveStep(cell="P1"), BITE, EndTurnStep())])
    npc = NpcController("wolf", PERSONA, planner)
    choices: list[Choice] = []
    for _ in range(3):
        choice = await npc.choose(*_wolf_turn(state))
        choices.append(choice)
        state, _ = apply(state, choice)
    assert isinstance(choices[0], MoveChoice)
    assert choices[1] == AttackChoice(attack="bite", target="aria")
    assert choices[2] == END
    assert len(planner.briefs) == 1


@pytest.mark.parametrize(("step", "expected"), [(SimpleStep(type="dodge"), SimpleChoice(type="dodge")), (BITE, None)])
@pytest.mark.asyncio
async def test_simple_and_attack_steps_need_an_offered_option(
    arena: Arena, step: SimpleStep | AttackStep, expected: Choice | None
) -> None:
    state, _ = arena(ROWS, FAR, forced_rolls=WOLF_FIRST)
    planner = _FakePlanner([_plan(step), _plan(EndTurnStep())])
    choice = await NpcController("wolf", PERSONA, planner).choose(*_wolf_turn(state))
    assert choice == (expected or END)
    assert len(planner.briefs) == (1 if expected else 2)  # an attack out of reach re-plans


@pytest.mark.asyncio
async def test_move_to_current_cell_is_skipped(arena: Arena) -> None:
    state, _ = arena(ROWS, ADJACENT, forced_rolls=WOLF_FIRST)
    planner = _FakePlanner([_plan(MoveStep(cell="P0"), BITE, EndTurnStep())])
    choice = await NpcController("wolf", PERSONA, planner).choose(*_wolf_turn(state))
    assert choice == AttackChoice(attack="bite", target="aria")
    assert len(planner.briefs) == 1


@pytest.mark.asyncio
async def test_only_end_turn_skips_the_planner(arena: Arena) -> None:
    state, _ = arena(ROWS, ADJACENT, forced_rolls=WOLF_FIRST)
    view, pending = _wolf_turn(state)
    idle = pending.model_copy(update={"options": [SimpleOption(type="end_turn", label="End turn", cost="free")]})
    planner = _FakePlanner([])
    assert await NpcController("wolf", PERSONA, planner).choose(view, idle) == END
    assert planner.briefs == []


@pytest.mark.asyncio
async def test_exhausted_plan_ends_turn(arena: Arena) -> None:
    state, _ = arena(ROWS, ADJACENT, forced_rolls=WOLF_FIRST)
    npc = NpcController("wolf", PERSONA, _FakePlanner([_plan(BITE)]))
    state, _ = apply(state, await npc.choose(*_wolf_turn(state)))
    assert await npc.choose(*_wolf_turn(state)) == END


@pytest.mark.asyncio
async def test_unknown_cell_id_triggers_replan(arena: Arena) -> None:
    state, _ = arena(ROWS, FAR, forced_rolls=WOLF_FIRST)
    planner = _FakePlanner([_plan(MoveStep(cell="P99")), _plan(MoveStep(cell="P1"))])
    npc = NpcController("wolf", PERSONA, planner)
    choice = await npc.choose(*_wolf_turn(state))
    assert isinstance(choice, MoveChoice)
    assert choice.to != (6, 2)
    assert len(planner.briefs) == 2


@pytest.mark.asyncio
async def test_second_failure_falls_back(arena: Arena) -> None:
    state, _ = arena(ROWS, FAR, forced_rolls=WOLF_FIRST)
    planner = _FakePlanner([_plan(MoveStep(cell="P99")), _plan(MoveStep(cell="P98"))])
    npc = NpcController("wolf", PERSONA, planner)
    view, pending = _wolf_turn(state)
    assert await npc.choose(view, pending) == await _basic(view, pending)
    assert len(planner.briefs) == 2


@pytest.mark.asyncio
async def test_planner_timeout_falls_back(arena: Arena) -> None:
    state, _ = arena(ROWS, FAR, forced_rolls=WOLF_FIRST)
    npc = NpcController("wolf", PERSONA, _SlowPlanner(), plan_timeout_s=0.01)
    view, pending = _wolf_turn(state)
    assert await npc.choose(view, pending) == await _basic(view, pending)


@pytest.mark.parametrize("error", [PlannerError("throttled"), TimeoutError(), _validation_error()])
@pytest.mark.asyncio
async def test_planner_error_falls_back(arena: Arena, error: Exception) -> None:
    state, _ = arena(ROWS, FAR, forced_rolls=WOLF_FIRST)
    planner = _FakePlanner([error])
    npc = NpcController("wolf", PERSONA, planner)
    view, pending = _wolf_turn(state)
    assert await npc.choose(view, pending) == await _basic(view, pending)
    state, _ = apply(state, await npc.choose(view, pending))
    await npc.choose(*_wolf_turn(state))
    assert len(planner.briefs) == 1  # the rest of the turn stays on the fallback


@pytest.mark.asyncio
async def test_no_progress_move_triggers_replan(arena: Arena) -> None:
    state, _ = arena(ROWS, FAR, forced_rolls=WOLF_FIRST)
    planner = _FakePlanner([_plan(MoveStep(cell="P1"), BITE), _plan(EndTurnStep())])
    npc = NpcController("wolf", PERSONA, planner)
    view, pending = _wolf_turn(state)
    assert isinstance(await npc.choose(view, pending), MoveChoice)
    assert await npc.choose(view, pending) == END  # same position: the move made no progress
    assert len(planner.briefs) == 2


@pytest.mark.asyncio
async def test_new_enemy_seen_triggers_replan(arena: Arena) -> None:
    state, _ = arena(ROWS, ADJACENT, forced_rolls=WOLF_FIRST)
    view, pending = _wolf_turn(state)
    hidden = view.model_copy(update={"creatures": [item for item in view.creatures if item.id != "aria"]})
    planner = _FakePlanner([_plan(BITE, BITE), _plan(EndTurnStep())])
    npc = NpcController("wolf", PERSONA, planner)
    assert await npc.choose(hidden, pending) == AttackChoice(attack="bite", target="aria")
    assert await npc.choose(view, pending) == END
    assert len(planner.briefs) == 2


@pytest.mark.asyncio
async def test_plan_discarded_on_new_round(arena: Arena) -> None:
    state, _ = arena(ROWS, ADJACENT, forced_rolls=WOLF_FIRST)
    view, pending = _wolf_turn(state)
    planner = _FakePlanner(
        [_plan(MoveStep(cell="P99")), _plan(BITE, BITE), _plan(MoveStep(cell="P99")), _plan(EndTurnStep())]
    )
    npc = NpcController("wolf", PERSONA, planner)
    assert await npc.choose(view, pending) == AttackChoice(attack="bite", target="aria")
    next_round = view.model_copy(update={"round": view.round + 1})
    # A fresh re-plan budget: the bad first plan re-plans instead of falling back to BasicPolicy's attack.
    assert await npc.choose(next_round, pending) == END
    assert len(planner.briefs) == 4


@pytest.mark.asyncio
async def test_reaction_uses_fallback(arena: Arena) -> None:
    state, _ = arena(ROWS, ADJACENT, forced_rolls=HERO_FIRST)
    state, _ = apply(state, MoveChoice(to=(1, 2)))
    assert state.pending is not None
    assert state.pending.kind == "reaction"
    planner = _FakePlanner([])
    npc = NpcController("wolf", PERSONA, planner)
    choice = await npc.choose(party_view(state, "b"), state.pending)
    assert isinstance(choice, OpportunityAttackChoice)
    assert planner.briefs == []


@pytest.mark.asyncio
async def test_narration_callback_and_memory_note(arena: Arena) -> None:
    state, _ = arena(ROWS, FAR, forced_rolls=WOLF_FIRST)
    first = _plan(MoveStep(cell="P99"), narration="The wolf circles.", intent="flank")
    planner = _FakePlanner([first, _plan(MoveStep(cell="P1"))])
    narrations: list[tuple[str, str]] = []
    npc = NpcController("wolf", PERSONA, planner, on_narration=lambda actor, text: narrations.append((actor, text)))
    await npc.choose(*_wolf_turn(state))
    assert narrations == [("wolf", "The wolf circles.")]
    assert 'you planned: flank — "The wolf circles."' in planner.briefs[1]


@pytest.mark.asyncio
async def test_plan_is_reported(arena: Arena) -> None:
    state, _ = arena(ROWS, FAR, forced_rolls=WOLF_FIRST)
    plans = [_plan(MoveStep(cell="P99"), narration="The wolf circles."), _plan(MoveStep(cell="P1"))]
    reports: list[tuple[str, PlanReport]] = []
    npc = NpcController(
        "wolf", PERSONA, _FakePlanner(list(plans)), on_plan=lambda actor, report: reports.append((actor, report))
    )
    await npc.choose(*_wolf_turn(state))
    assert [(actor, report.plan) for actor, report in reports] == [("wolf", plans[0]), ("wolf", plans[1])]
    assert all(report.latency_s >= 0 for _, report in reports)


@pytest.mark.parametrize(
    ("make_planner", "timeout_s"), [(lambda: _FakePlanner([PlannerError("throttled")]), 20.0), (_SlowPlanner, 0.01)]
)
@pytest.mark.asyncio
async def test_failed_plan_reports_nothing(
    arena: Arena, make_planner: Callable[[], _FakePlanner | _SlowPlanner], timeout_s: float
) -> None:
    state, _ = arena(ROWS, FAR, forced_rolls=WOLF_FIRST)
    reports: list[tuple[str, PlanReport]] = []
    npc = NpcController(
        "wolf",
        PERSONA,
        make_planner(),
        plan_timeout_s=timeout_s,
        on_plan=lambda actor, report: reports.append((actor, report)),
    )
    view, pending = _wolf_turn(state)
    assert await npc.choose(view, pending) == await _basic(view, pending)
    assert reports == []


@pytest.mark.asyncio
async def test_full_encounter_with_npc_controllers(content: ContentDB, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="dnd.agents.npc")
    state, _ = new_game(content, "wolf_ambush", seed=11)
    planner = _ConstantPlanner(_plan(MoveStep(cell="P1"), AttackStep(attack="bite", target="aria")))
    policy = BasicPolicy()
    controllers: dict[str, Controller] = {
        creature_id: policy
        if creature.party == "heroes"
        else NpcController(creature_id, Persona(name=creature.name), planner)
        for creature_id, creature in state.creatures.items()
    }

    async def emit(step: Step) -> None:
        pass

    final = await run_session(state, controllers, emit)  # raises SessionStalled if a controller stalls
    assert final.outcome is not None
    assert planner.calls >= 1
    assert any("re-plans" in message for message in caplog.messages)
    assert any("falls back" in message for message in caplog.messages)
    assert load_game(save_game(final), content).model_dump() == final.model_dump()


SPELL_ROWS = [
    "##############",
    "#.......#....#",
    "#.......#....#",
    "#.......#....#",
    "#.......#....#",
    "#.......#....#",
    "##############",
]
WREN = ("a", "wren", "character", "wren", (2, 3))
WOLVES = [("b", "wolf_1", "monster", "wolf", (6, 3)), ("b", "wolf_2", "monster", "wolf", (7, 3))]
SHATTER = CastStep(spell="shatter", slot=2, focus="wolf_2")


async def _wren_cast_then_aim(
    arena: Arena, planner: _FakePlanner | _ConstantPlanner, members: list[tuple[str, str, str, str, Cell]]
) -> tuple[NpcController, GameState, Choice, Choice]:
    state, _ = arena(SPELL_ROWS, members, forced_rolls=[20, *[1] * (len(members) - 1)])
    npc = NpcController("wren", Persona(name="Wren"), planner)
    assert state.pending is not None
    cast = await npc.choose(party_view(state, "a"), state.pending)
    state, _ = apply(state, cast)
    assert state.pending is not None
    assert state.pending.kind == "aim"
    aim = await npc.choose(party_view(state, "a"), state.pending)
    return npc, state, cast, aim


@pytest.mark.asyncio
async def test_npc_answers_aim_step_without_llm(arena: Arena) -> None:
    planner = _ConstantPlanner(_plan(SHATTER, EndTurnStep()))
    _, state, cast, aim = await _wren_cast_then_aim(arena, planner, [WREN, *WOLVES])
    assert cast == CastChoice(spell="shatter", slot=2)
    assert isinstance(aim, AimChoice)
    assert planner.calls == 1
    state, events = apply(state, aim)
    assert {event.target for event in events if isinstance(event, DamageDealt)} == {"wolf_1", "wolf_2"}


@pytest.mark.asyncio
async def test_npc_cancels_when_no_aim_scores(arena: Arena) -> None:
    planner = _ConstantPlanner(_plan(SHATTER, EndTurnStep()))
    npc, state, _, aim = await _wren_cast_then_aim(arena, planner, [WREN, WOLVES[0]])
    assert aim == SimpleChoice(type="cancel")
    state, _ = apply(state, aim)
    assert state.pending is not None
    assert await npc.choose(party_view(state, "a"), state.pending) == END  # the plan goes on after the cancel
    assert planner.calls == 1


@pytest.mark.asyncio
async def test_npc_casts_misty_step_to_a_candidate_cell(arena: Arena) -> None:
    state, _ = arena(SPELL_ROWS, [WREN, WOLVES[0]], forced_rolls=[20, 1])
    view = party_view(state, "a")
    assert state.pending is not None
    cell = next(candidate for candidate in candidate_cells(view, state.pending, "wren") if candidate.id == "P1")
    planner = _ConstantPlanner(_plan(CastStep(spell="misty_step", slot=2, focus="P1"), EndTurnStep()))
    npc = NpcController("wren", Persona(name="Wren"), planner)
    cast = await npc.choose(view, state.pending)
    state, _ = apply(state, cast)
    assert state.pending is not None
    aim = await npc.choose(party_view(state, "a"), state.pending)
    assert aim == AimChoice(at=cell.cell)
    unknown = _ConstantPlanner(_plan(CastStep(spell="misty_step", slot=2, focus="P99")))
    _, _, _, bad_aim = await _wren_cast_then_aim(arena, unknown, [WREN, WOLVES[0]])
    assert bad_aim == SimpleChoice(type="cancel")


@pytest.mark.parametrize(
    "step",
    [
        CastStep(spell="shatter", slot=1),  # no level 1 slot offered for it
        CastStep(spell="fire_bolt", slot=None, targets=["nobody"]),
        CastStep(spell="fire_bolt", slot=None, targets=["wolf_1", "wolf_2"]),
        CastStep(spell="shatter", slot=2, targets=["wolf_1"]),
        CastStep(spell="fireball", slot=3),
    ],
)
def test_cast_step_needs_an_offered_option(arena: Arena, step: CastStep) -> None:
    state, _ = arena(SPELL_ROWS, [WREN, *WOLVES], forced_rolls=[20, 1, 1])
    assert state.pending is not None
    assert _match(step, state.pending, {}) is None


def test_cast_step_matches_an_offered_option(arena: Arena) -> None:
    state, _ = arena(SPELL_ROWS, [WREN, *WOLVES], forced_rolls=[20, 1, 1])
    assert state.pending is not None
    fire_bolt = CastStep(spell="fire_bolt", targets=["wolf_1"])
    assert _match(fire_bolt, state.pending, {}) == CastChoice(spell="fire_bolt", targets=["wolf_1"])
    repeated = CastStep(spell="magic_missile", slot=1, targets=["wolf_1", "wolf_1", "wolf_2"])
    assert _match(repeated, state.pending, {}) == CastChoice(
        spell="magic_missile", slot=1, targets=["wolf_1", "wolf_1", "wolf_2"]
    )


@pytest.mark.parametrize("slot", [0, 1])
def test_cast_step_drops_the_slot_of_a_cantrip(arena: Arena, slot: int) -> None:
    state, _ = arena(SPELL_ROWS, [WREN, *WOLVES], forced_rolls=[20, 1, 1])
    assert state.pending is not None
    step = CastStep(spell="fire_bolt", slot=slot, targets=["wolf_1"])
    assert _match(step, state.pending, {}) == CastChoice(spell="fire_bolt", targets=["wolf_1"])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("step", "remembered"), [(SHATTER, True), (CastStep(spell="fire_bolt", targets=["wolf_1"]), False)]
)
async def test_npc_remembers_only_cast_steps_that_open_an_aim(arena: Arena, step: CastStep, remembered: bool) -> None:
    state, _ = arena(SPELL_ROWS, [WREN, *WOLVES], forced_rolls=[20, 1, 1])
    npc = NpcController("wren", Persona(name="Wren"), _ConstantPlanner(_plan(step, EndTurnStep())))
    assert state.pending is not None
    await npc.choose(party_view(state, "a"), state.pending)
    assert (npc._casting is not None) is remembered


@pytest.mark.asyncio
async def test_npc_clears_cast_plan_when_a_new_turn_starts(arena: Arena) -> None:
    state, _ = arena(SPELL_ROWS, [WREN, *WOLVES], forced_rolls=[20, 1, 1])
    npc = NpcController("wren", Persona(name="Wren"), _ConstantPlanner(_plan(SHATTER, EndTurnStep())))
    assert state.pending is not None
    await npc.choose(party_view(state, "a"), state.pending)
    assert npc._casting is not None
    npc._start_turn(2)
    assert npc._casting is None


@pytest.mark.parametrize(
    ("condition", "expected"),
    [("poisoned", "poisoned"), (None, None)],
)
def test_npc_passes_the_cure_condition(arena: Arena, condition: str | None, expected: str | None) -> None:
    members = [("a", "ione", "character", "ione", (2, 2)), ("a", "aria", "character", "aria", (3, 2))]
    members.append(("b", "ghoul", "monster", "ghoul", (8, 2)))
    state, _ = arena(ROWS, members, forced_rolls=[20, 1, 1])
    state.creatures["aria"].conditions.extend(
        ActiveCondition(condition=name, source="test") for name in ("paralyzed", "poisoned")
    )
    assert state.pending is not None
    state.pending = state.pending.model_copy(update={"options": turn_options(state, state.creatures["ione"])})
    step = CastStep(spell="lesser_restoration", slot=2, targets=["aria"], condition=condition)
    choice = _match(step, state.pending, {})
    # With two curable conditions the cast needs the condition id; without it the step is not offered.
    assert (choice.condition if isinstance(choice, CastChoice) else None) == expected
    assert (choice is not None) == (condition is not None)


@pytest.mark.parametrize(
    ("cost", "expected"),
    [
        ("action", AttackChoice(attack="axe", target="wolf")),
        ("bonus_action", AttackChoice(attack="axe", target="wolf", bonus=True)),
    ],
)
def test_attack_step_takes_the_bonus_flag_from_the_option(cost: OptionCost, expected: AttackChoice) -> None:
    option = AttackOption(label="Axe", cost=cost, attack="axe", targets=["wolf"])
    pending = PendingChoice(actor="torva", kind="turn", options=[option])
    step = AttackStep(attack="axe", target="wolf")
    assert _match(step, pending, {}) == expected


def test_a_free_self_use_step_is_matched_like_any_use_option() -> None:
    option = UseOption(label="Reckless Attack", cost="free", action="reckless_attack", targets=["torva"])
    pending = PendingChoice(actor="torva", kind="turn", options=[option])
    step = UseStep(action="reckless_attack", target="torva")
    assert _match(step, pending, {}) == UseChoice(action="reckless_attack", target="torva")


HIDE_ROWS = ["############", "#..........#", "#,,........#", "#..........#", "############"]
HIDE_MEMBERS = [("a", "kestrel", "character", "kestrel", (1, 2)), ("b", "wolf", "monster", "wolf", (9, 2))]


@pytest.mark.parametrize(
    ("step", "expected"),
    [
        (SimpleStep(type="hide"), SimpleChoice(type="hide", bonus=False)),
        (SimpleStep(type="hide", bonus=True), SimpleChoice(type="hide", bonus=True)),
    ],
    ids=["action cost", "bonus cost"],
)
@pytest.mark.asyncio
async def test_npc_executes_hide_step_with_option_cost(arena: Arena, step: SimpleStep, expected: Choice) -> None:
    state, _ = arena(HIDE_ROWS, HIDE_MEMBERS, forced_rolls=HERO_FIRST)
    assert state.pending is not None
    offered = [option for option in state.pending.options if isinstance(option, SimpleOption) and option.type == "hide"]
    assert {option.cost for option in offered} == {"action", "bonus_action"}
    view = party_view(state, "a")
    planner = _FakePlanner([_plan(step)])
    choice = await NpcController("kestrel", PERSONA, planner).choose(view, state.pending)
    assert choice == expected


@pytest.mark.asyncio
async def test_npc_hide_step_without_cost_takes_any_offered_option(arena: Arena) -> None:
    state, _ = arena(HIDE_ROWS, HIDE_MEMBERS, forced_rolls=HERO_FIRST)
    assert state.pending is not None
    only_bonus = state.pending.model_copy(
        update={
            "options": [o for o in state.pending.options if not (isinstance(o, SimpleOption) and o.cost == "action")]
        }
    )
    choice = await NpcController("kestrel", PERSONA, _FakePlanner([_plan(SimpleStep(type="hide"))])).choose(
        party_view(state, "a"), only_bonus
    )
    assert choice == SimpleChoice(type="hide", bonus=True)


@pytest.mark.asyncio
async def test_npc_owner_commands_summon_after_the_plan(summoner: Summoner) -> None:
    state, _, _, _ = summoner(control="commanded", targetable=False)
    state.creatures["wolf"].position = (3, 1)  # next to the summon
    state, _ = apply(state, CastChoice(spell=SPELL_ID, slot=1))
    planner = _FakePlanner([_plan()])
    npc = NpcController("wren", PERSONA, planner)
    chosen: list[Choice] = []
    for _ in range(10):
        assert state.pending is not None
        choice = await npc.choose(party_view(state, "heroes"), state.pending)
        chosen.append(choice)
        if choice == END:
            break
        state, _ = apply(state, choice)
    assert isinstance(chosen[0], SummonAttackChoice)
    assert chosen[-1] == END
    assert all(isinstance(choice, SummonAttackChoice | SummonMoveChoice) for choice in chosen[:-1])
    assert len(planner.briefs) == 1
