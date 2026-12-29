from collections.abc import Callable

import pytest
from pytest_mock import MockerFixture

from dnd.agents import BasicPolicy, Controller, ScriptedController, ScriptExhausted
from dnd.content import ContentDB
from dnd.engine import SaveFile, load_game, new_game, save_game
from dnd.engine.choices import AttackChoice, CastChoice, Choice, IllegalChoice, MoveChoice, PendingChoice, SimpleChoice
from dnd.engine.events import Event, InitiativeRolled
from dnd.engine.state import GameState
from dnd.engine.view import PartyView
from dnd.server.session import SessionStalled, Step, run_session
from tests.dnd.conftest import SPELL_ID, Summoner

Arena = Callable[..., tuple[GameState, list[Event]]]


async def _play(content: ContentDB, seed: int) -> tuple[GameState, list[Event]]:
    state, events = new_game(content, "wolf_ambush", seed=seed)
    policy = BasicPolicy()
    log = list(events)

    async def emit(step: Step) -> None:
        log.extend(step.events)

    final = await run_session(state, dict.fromkeys(state.creatures, policy), emit)
    return final, log


@pytest.mark.asyncio
async def test_full_slice_encounter_finishes_deterministically(content: ContentDB) -> None:
    first, second = await _play(content, 11), await _play(content, 11)
    assert first[0].outcome is not None
    assert first[1] == second[1]


@pytest.mark.asyncio
async def test_replay_of_session_matches(content: ContentDB) -> None:
    final, _ = await _play(content, 11)
    assert load_game(save_game(final), content).model_dump() == final.model_dump()


@pytest.mark.asyncio
async def test_session_save_survives_json(content: ContentDB) -> None:
    final, _ = await _play(content, 11)
    assert any(isinstance(choice, MoveChoice) for choice in final.history)
    assert any(isinstance(choice, AttackChoice) for choice in final.history)
    restored = SaveFile.model_validate_json(save_game(final).model_dump_json())
    assert load_game(restored, content).model_dump() == final.model_dump()


@pytest.mark.asyncio
async def test_scripted_controller_drives_session(content: ContentDB) -> None:
    state, _ = new_game(content, "wolf_ambush", seed=11)
    policy = BasicPolicy()
    scripted = ScriptedController([SimpleChoice(type="end_turn")] * 400)
    controllers: dict[str, Controller] = {
        creature_id: scripted if creature.kind == "character" else policy
        for creature_id, creature in state.creatures.items()
    }
    batches: list[list[Event]] = []

    async def emit(step: Step) -> None:
        batches.append(step.events)

    final = await run_session(state, controllers, emit)
    assert final.outcome is not None
    assert batches
    assert SimpleChoice(type="end_turn") in final.history


@pytest.mark.asyncio
async def test_exhausted_script_raises(content: ContentDB) -> None:
    state, _ = new_game(content, "wolf_ambush", seed=11)

    async def emit(step: Step) -> None:
        pass

    controllers: dict[str, Controller] = {creature_id: ScriptedController([]) for creature_id in state.creatures}
    with pytest.raises(ScriptExhausted):
        await run_session(state, controllers, emit)


@pytest.mark.asyncio
async def test_runaway_session_is_stopped(content: ContentDB) -> None:
    state, _ = new_game(content, "wolf_ambush", seed=11)
    policy = BasicPolicy()

    async def emit(step: Step) -> None:
        pass

    with pytest.raises(SessionStalled):
        await run_session(state, dict.fromkeys(state.creatures, policy), emit, max_choices=2)


class _Recorder:
    """A policy that records every observation it receives."""

    def __init__(self, inner: Controller | None = None) -> None:
        self.policy = inner or BasicPolicy()
        self.observations: list[tuple[PartyView, list[Event]]] = []

    async def choose(self, view: PartyView, pending: PendingChoice) -> Choice:
        return await self.policy.choose(view, pending)

    def observe(self, view: PartyView, events: list[Event]) -> None:
        self.observations.append((view, events))


@pytest.mark.asyncio
async def test_observers_never_see_hidden_actors(arena: Arena) -> None:
    # The wall hides the hero at (1, 1) from the wolf at (4, 3).
    state, initial = arena(
        ["#######", "#.....#", "#.###.#", "#.....#", "#######"],
        [("a", "hero", "character", "aria", (1, 1)), ("b", "wolf", "monster", "wolf", (4, 3))],
    )
    recorder = _Recorder(ScriptedController([SimpleChoice(type="end_turn")] * 10))
    controllers: dict[str, Controller] = {
        "hero": ScriptedController([SimpleChoice(type="end_turn")] * 10),
        "wolf": recorder,
    }
    raw: list[Event] = list(initial)

    async def emit(step: Step) -> None:
        raw.extend(step.events)

    with pytest.raises(SessionStalled):
        await run_session(state, controllers, emit, initial_events=initial, max_choices=4)
    seen = [event for _, batch in recorder.observations for event in batch]
    assert isinstance(seen[0], InitiativeRolled)
    assert any(getattr(event, "actor", None) == "hero" for event in raw)
    assert not any(getattr(event, "actor", None) == "hero" for event in seen)
    assert all(view.party == "b" for view, _ in recorder.observations)


@pytest.mark.asyncio
async def test_shared_observer_called_once_per_batch(content: ContentDB) -> None:
    state, _ = new_game(content, "wolf_ambush", seed=11)
    recorder = _Recorder()
    batches: list[list[Event]] = []

    async def emit(step: Step) -> None:
        batches.append(step.events)

    await run_session(state, dict.fromkeys(state.creatures, recorder), emit)
    # One call before the loop (no initial events) plus one per applied choice.
    assert len(recorder.observations) == len(batches) + 1


async def _noop(step: Step) -> None:
    pass


def _hero_script_controllers(state: GameState, script: list[Choice]) -> dict[str, Controller]:
    policy = BasicPolicy()
    scripted = ScriptedController(script)
    return {
        creature_id: scripted if creature.kind == "character" else policy
        for creature_id, creature in state.creatures.items()
    }


@pytest.mark.asyncio
async def test_initial_events_are_emitted_first(content: ContentDB) -> None:
    state, initial = new_game(content, "wolf_ambush", seed=11)
    steps: list[Step] = []

    async def emit(step: Step) -> None:
        steps.append(step)

    await run_session(state, dict.fromkeys(state.creatures, BasicPolicy()), emit, initial_events=initial)
    assert steps[0] == Step(state, state, initial)


@pytest.mark.asyncio
async def test_emit_gets_states_around_each_apply(content: ContentDB) -> None:
    state, _ = new_game(content, "wolf_ambush", seed=11)
    steps: list[Step] = []

    async def emit(step: Step) -> None:
        steps.append(step)

    with pytest.raises(SessionStalled):
        await run_session(state, dict.fromkeys(state.creatures, BasicPolicy()), emit, max_choices=5)
    assert len(steps) == 5
    for step in steps:
        assert len(step.before.history) + 1 == len(step.after.history)
        assert step.after.history[:-1] == step.before.history


@pytest.mark.asyncio
async def test_illegal_choice_is_reported_and_reasked(content: ContentDB) -> None:
    state, _ = new_game(content, "wolf_ambush", seed=11)
    bad = AttackChoice(attack="longsword", target="nobody")
    controllers = _hero_script_controllers(state, [bad] + [SimpleChoice(type="end_turn")] * 400)
    rejected: list[tuple[str, Choice]] = []

    async def on_illegal(actor_id: str, choice: Choice, error: IllegalChoice) -> None:
        rejected.append((actor_id, choice))

    final = await run_session(state, controllers, _noop, on_illegal=on_illegal)
    assert len(rejected) == 1
    assert rejected[0][1] == bad
    assert bad not in final.history
    assert final.outcome is not None


@pytest.mark.asyncio
async def test_illegal_choice_counts_toward_max_choices(content: ContentDB) -> None:
    state, _ = new_game(content, "wolf_ambush", seed=11)
    bad = AttackChoice(attack="longsword", target="nobody")
    controllers = _hero_script_controllers(state, [bad] * 50)

    async def on_illegal(actor_id: str, choice: Choice, error: IllegalChoice) -> None:
        pass

    with pytest.raises(SessionStalled):
        await run_session(state, controllers, _noop, max_choices=5, on_illegal=on_illegal)


@pytest.mark.asyncio
async def test_illegal_choice_without_callback_raises(content: ContentDB) -> None:
    state, _ = new_game(content, "wolf_ambush", seed=11)
    controllers = _hero_script_controllers(state, [AttackChoice(attack="longsword", target="nobody")] * 5)
    with pytest.raises(IllegalChoice):
        await run_session(state, controllers, _noop)


def _cast_then_end(spell: str) -> Controller:
    return ScriptedController([CastChoice(spell=spell, slot=1)] + [SimpleChoice(type="end_turn")] * 20)


@pytest.mark.asyncio
async def test_session_creates_controller_for_new_summon(summoner: Summoner, mocker: MockerFixture) -> None:
    state, _, _, _ = summoner(control="own_turn")
    summon_id = f"wren.{SPELL_ID}.1"
    summon_controller = mocker.Mock()
    summon_controller.choose = mocker.AsyncMock(return_value=SimpleChoice(type="end_turn"))
    controller_for = mocker.Mock(return_value=summon_controller)
    controllers: dict[str, Controller] = {"wren": _cast_then_end(SPELL_ID), "wolf": BasicPolicy()}

    async def emit(step: Step) -> None:
        pass

    with pytest.raises(SessionStalled):
        await run_session(state, controllers, emit, max_choices=6, controller_for=controller_for)
    controller_for.assert_called_once()
    assert controller_for.call_args.args[1].id == summon_id
    assert controller_for.call_args.args[0].creatures[summon_id].summon is not None  # the state after the cast
    summon_controller.choose.assert_awaited()
    assert summon_id not in controllers


@pytest.mark.asyncio
async def test_session_registers_observing_summon_controller(summoner: Summoner) -> None:
    state, _, _, _ = summoner(control="own_turn")
    recorder = _Recorder(ScriptedController([SimpleChoice(type="end_turn")] * 20))

    async def emit(step: Step) -> None:
        pass

    controllers: dict[str, Controller] = {"wren": _cast_then_end(SPELL_ID), "wolf": BasicPolicy()}
    with pytest.raises(SessionStalled):
        await run_session(state, controllers, emit, max_choices=6, controller_for=lambda _state, _creature: recorder)
    assert recorder.observations
    assert all(view.party == "heroes" for view, _ in recorder.observations)


@pytest.mark.asyncio
async def test_session_without_factory_raises_a_key_error_naming_the_actor(summoner: Summoner) -> None:
    state, _, _, _ = summoner(control="own_turn")

    async def emit(step: Step) -> None:
        pass

    controllers: dict[str, Controller] = {"wren": _cast_then_end(SPELL_ID), "wolf": BasicPolicy()}
    with pytest.raises(KeyError, match=f"wren.{SPELL_ID}.1"):
        await run_session(state, controllers, emit, max_choices=10)
