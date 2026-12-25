import pytest

from dnd.agents import BasicPolicy, Controller, ScriptedController, ScriptExhausted
from dnd.content import ContentDB
from dnd.engine import SaveFile, load_game, new_game, save_game
from dnd.engine.choices import AttackChoice, MoveChoice, SimpleChoice
from dnd.engine.events import Event
from dnd.engine.state import GameState
from dnd.server.session import SessionStalled, run_session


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
