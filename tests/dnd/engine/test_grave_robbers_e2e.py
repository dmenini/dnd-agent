import pytest

from dnd.agents import BasicPolicy
from dnd.content import ContentDB
from dnd.engine import load_game, new_game, save_game
from dnd.engine.events import AttackRolled, DamageDealt, Event, SpellCast
from dnd.server.session import Step, run_session

MAX_ROUNDS = 20
HEROES = {"aria", "wren", "ione"}


@pytest.mark.asyncio
@pytest.mark.parametrize("seed", [1, 2, 3])
async def test_grave_robbers_ends_in_a_hero_victory_and_replays(content: ContentDB, seed: int) -> None:
    state, events = new_game(content, "grave_robbers", seed)
    log: list[Event] = list(events)

    async def emit(step: Step) -> None:
        log.extend(step.events)

    policy = BasicPolicy()
    final = await run_session(
        state, dict.fromkeys(state.creatures, policy), emit, controller_for=lambda _state, _creature: policy
    )
    assert final.outcome is not None
    assert (final.outcome.result, final.outcome.winner) == ("victory", "heroes")
    assert final.round <= MAX_ROUNDS
    damage = [event for event in log if isinstance(event, DamageDealt)]
    assert any(event.source in HEROES for event in damage)
    enemy_acted = any(isinstance(event, AttackRolled) and event.actor not in HEROES for event in log)
    assert enemy_acted or any(event.source not in HEROES for event in damage)
    ione_spells = {event.spell for event in log if isinstance(event, SpellCast) and event.actor == "ione"}
    assert ione_spells - {"spiritual_weapon"}  # a cleric spell, not only her summon
    assert load_game(save_game(final), content).model_dump() == final.model_dump()
