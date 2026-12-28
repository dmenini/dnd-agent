import pytest

from dnd.agents import BasicPolicy
from dnd.content import ContentDB
from dnd.engine import load_game, new_game, save_game
from dnd.engine.events import Event, SpellCast
from dnd.server.session import Step, run_session

MAX_ROUNDS = 20


@pytest.mark.asyncio
@pytest.mark.parametrize("seed", [1, 2, 3])
async def test_grave_robbers_plays_to_the_end_and_replays(content: ContentDB, seed: int) -> None:
    state, events = new_game(content, "grave_robbers", seed)
    log: list[Event] = list(events)

    async def emit(step: Step) -> None:
        log.extend(step.events)

    final = await run_session(state, dict.fromkeys(state.creatures, BasicPolicy()), emit)
    assert final.outcome is not None
    assert final.round <= MAX_ROUNDS
    assert any(isinstance(event, SpellCast) and event.actor == "ione" for event in log)
    assert load_game(save_game(final), content).model_dump() == final.model_dump()
