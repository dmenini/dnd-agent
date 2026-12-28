import pytest

from dnd.agents import BasicPolicy
from dnd.content import ContentDB
from dnd.engine import new_game
from dnd.engine.events import ActionTaken, EncounterEnded, Event
from dnd.server.session import Step, run_session


@pytest.mark.asyncio
@pytest.mark.parametrize("seed", [1, 2, 3])
async def test_reed_ambush_plays_to_the_end(content: ContentDB, seed: int) -> None:
    state, events = new_game(content, "reed_ambush", seed)
    log: list[Event] = list(events)

    async def emit(step: Step) -> None:
        log.extend(step.events)

    final = await run_session(state, dict.fromkeys(state.creatures, BasicPolicy()), emit)
    assert final.outcome is not None
    assert any(isinstance(event, EncounterEnded) for event in log)
    hides = [event for event in log if isinstance(event, ActionTaken) and event.action == "hide"]
    assert hides  # the policy hides while it closes in
