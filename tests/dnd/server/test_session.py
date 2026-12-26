from collections.abc import Callable

import pytest

from dnd.agents import BasicPolicy, Controller, ScriptedController, ScriptExhausted
from dnd.content import ContentDB
from dnd.engine import SaveFile, load_game, new_game, save_game
from dnd.engine.choices import AttackChoice, Choice, MoveChoice, PendingChoice, SimpleChoice
from dnd.engine.events import Event, InitiativeRolled
from dnd.engine.state import GameState
from dnd.engine.view import PartyView
from dnd.server.session import SessionStalled, run_session

Arena = Callable[..., tuple[GameState, list[Event]]]


async def _play(content: ContentDB, seed: int) -> tuple[GameState, list[Event]]:
    state, events = new_game(content, "wolf_ambush", seed=seed)
    policy = BasicPolicy()
    log = list(events)

    async def emit(batch: list[Event]) -> None:
        log.extend(batch)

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

    async def emit(batch: list[Event]) -> None:
        batches.append(batch)

    final = await run_session(state, controllers, emit)
    assert final.outcome is not None
    assert batches
    assert SimpleChoice(type="end_turn") in final.history


@pytest.mark.asyncio
async def test_exhausted_script_raises(content: ContentDB) -> None:
    state, _ = new_game(content, "wolf_ambush", seed=11)

    async def emit(batch: list[Event]) -> None:
        pass

    controllers: dict[str, Controller] = {creature_id: ScriptedController([]) for creature_id in state.creatures}
    with pytest.raises(ScriptExhausted):
        await run_session(state, controllers, emit)


@pytest.mark.asyncio
async def test_runaway_session_is_stopped(content: ContentDB) -> None:
    state, _ = new_game(content, "wolf_ambush", seed=11)
    policy = BasicPolicy()

    async def emit(batch: list[Event]) -> None:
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

    async def emit(batch: list[Event]) -> None:
        raw.extend(batch)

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

    async def emit(batch: list[Event]) -> None:
        batches.append(batch)

    await run_session(state, dict.fromkeys(state.creatures, recorder), emit)
    # One call before the loop (no initial events) plus one per applied choice.
    assert len(recorder.observations) == len(batches) + 1
