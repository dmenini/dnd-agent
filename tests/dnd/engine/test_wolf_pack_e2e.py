import pytest

from dnd.agents import BasicPolicy
from dnd.content import ContentDB
from dnd.engine import new_game
from dnd.engine.events import Event, SpellCast
from dnd.server.session import Step, run_session


@pytest.mark.asyncio
@pytest.mark.parametrize("seed", [1, 2, 3])
async def test_wolf_pack_ends_with_basic_policy(content: ContentDB, seed: int) -> None:
    state, events = new_game(content, "wolf_pack", seed)
    log: list[Event] = list(events)

    async def emit(step: Step) -> None:
        log.extend(step.events)

    policy = BasicPolicy()
    final = await run_session(
        state, dict.fromkeys(state.creatures, policy), emit, controller_for=lambda _state, _creature: policy
    )
    assert final.outcome is not None
    assert final.outcome.result in {"victory", "disengaged"}
    wren_spells = {event.spell for event in log if isinstance(event, SpellCast) and event.actor == "wren"}
    assert any(content.spells[spell].damage is not None for spell in wren_spells)  # not only her familiar
