import pytest

from dnd.agents import BasicPolicy
from dnd.agents.npc import NpcController
from dnd.agents.plan import AttackStep, EndTurnStep, MoveStep, PlannerError, SimpleStep, TurnPlan, UseStep
from dnd.content import ContentDB, default_content
from dnd.engine import apply, new_game
from dnd.engine.choices import CastChoice
from dnd.engine.events import EncounterEnded, Event, TurnStarted
from dnd.server.play import (
    DEFAULT_MAX_ROUNDS,
    InspectingPlanner,
    _make_emitter,
    _RoundCapReached,
    check_round_cap,
    parse_args,
    summon_controllers,
)
from dnd.server.session import Step
from tests.dnd.conftest import SPELL_ID, Summoner

BRIEF = "BRIEF-TEXT-MARKER"
PLAN = TurnPlan(
    steps=[
        MoveStep(cell="P2"),
        AttackStep(attack="bite", target="aria"),
        SimpleStep(type="dash"),
        UseStep(action="potion", target="bram"),
        EndTurnStep(),
    ],
    narration="The wolf lunges.",
    intent="reach the cleric",
)


class _FakePlanner:
    def __init__(self, error: Exception | None = None) -> None:
        self._error = error

    async def plan(self, brief: str) -> TurnPlan:
        if self._error is not None:
            raise self._error
        return PLAN


@pytest.mark.asyncio
async def test_inspecting_planner_prints_steps_and_returns_plan() -> None:
    lines: list[str] = []
    result = await InspectingPlanner(_FakePlanner(), lines.append).plan(BRIEF)
    assert result is PLAN
    assert lines[:5] == [
        "  1. move P2",
        "  2. attack aria with bite",
        "  3. simple dash",
        "  4. use potion on bram",
        "  5. end turn",
    ]
    assert "  intent: reach the cleric" in lines
    assert '  narration: "The wolf lunges."' in lines


@pytest.mark.parametrize("show_brief", [True, False])
@pytest.mark.asyncio
async def test_inspecting_planner_shows_brief_only_when_asked(show_brief: bool) -> None:
    lines: list[str] = []
    await InspectingPlanner(_FakePlanner(), lines.append, show_brief=show_brief).plan(BRIEF)
    assert (BRIEF in lines) is show_brief
    assert ("--- brief ---" in lines) is show_brief


@pytest.mark.asyncio
@pytest.mark.parametrize("show_brief", [True, False])
async def test_inspecting_planner_reports_and_reraises_failure(show_brief: bool) -> None:
    lines: list[str] = []
    error = PlannerError("boom")
    with pytest.raises(PlannerError) as raised:
        await InspectingPlanner(_FakePlanner(error), lines.append, show_brief=show_brief).plan(BRIEF)
    assert raised.value is error
    assert (BRIEF in lines) is show_brief
    assert any(line.startswith("  planner failed:") for line in lines)


def test_round_cap_raises_only_past_the_cap() -> None:
    check_round_cap(TurnStarted(actor="a", round=DEFAULT_MAX_ROUNDS), DEFAULT_MAX_ROUNDS)
    with pytest.raises(_RoundCapReached):
        check_round_cap(TurnStarted(actor="a", round=DEFAULT_MAX_ROUNDS + 1), DEFAULT_MAX_ROUNDS)


@pytest.mark.asyncio
async def test_emitter_prints_disengage(content: ContentDB, capsys: pytest.CaptureFixture[str]) -> None:
    state, _ = new_game(content, "wolf_ambush", seed=1)
    ended: list[Event] = [EncounterEnded(result="disengaged", winner=None, round=4)]
    await _make_emitter({}, DEFAULT_MAX_ROUNDS)(Step(state, state, ended))
    assert capsys.readouterr().out == "The parties lost track of each other and regroup.\n"


@pytest.mark.parametrize(
    ("argv", "encounter"),
    [([], "wolf_ambush"), (["3", "--encounter", "wolf_pack"], "wolf_pack")],
)
def test_parse_args_encounter(argv: list[str], encounter: str) -> None:
    assert parse_args(argv).encounter == encounter


def test_summon_controllers_play_hero_summons_and_plan_raider_summons(summoner: Summoner) -> None:
    state, _, _, _ = summoner()
    state, _ = apply(state, CastChoice(spell=SPELL_ID, slot=1))
    hero_summon = state.creatures[f"wren.{SPELL_ID}.1"]
    raider_summon = hero_summon.model_copy(
        update={
            "id": "wolf.howl.2",
            "party": "foes",
            "summon": hero_summon.summon.model_copy(update={"owner": "wolf"}),  # type: ignore[union-attr]
        }
    )
    state.creatures[raider_summon.id] = raider_summon
    controller_for = summon_controllers(default_content(), _FakePlanner(), lambda: state)
    assert isinstance(controller_for(hero_summon), BasicPolicy)
    assert isinstance(controller_for(raider_summon), NpcController)
