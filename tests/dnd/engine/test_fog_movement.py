from collections.abc import Callable

import pytest

from dnd.agents import BasicPolicy
from dnd.content import ContentDB
from dnd.engine import apply, new_game, party_view, preview_move
from dnd.engine.choices import MoveChoice, MoveOption
from dnd.engine.events import Event, Moved
from dnd.engine.movement import reachable_for
from dnd.engine.state import GameState
from dnd.engine.visibility import knows

Arena = Callable[..., tuple[GameState, list[Event]]]

# The wolf at (3, 3) is hidden from the hero at (1, 1) by the wall at (2, 2). The only route to (4, 3) passes it.
ROWS = ["#######", "#.....#", "#.###.#", "#.....#", "#######"]
MEMBERS = [("a", "hero", "character", "aria", (1, 1)), ("b", "wolf", "monster", "wolf", (3, 3))]
HERO_FIRST = [20, 1]
SEEDS = [3, 7, 11]


def test_hidden_enemy_cell_is_reachable_and_routed_through(arena: Arena) -> None:
    state, _ = arena(ROWS, MEMBERS, forced_rolls=HERO_FIRST)
    assert state.pending is not None
    move = next(option for option in state.pending.options if isinstance(option, MoveOption))
    assert "3,3" in move.reachable
    preview = preview_move(state, "hero", (4, 3))
    assert preview.path == [(1, 2), (1, 3), (2, 3), (3, 3), (4, 3)]
    assert preview.provokes == []


def test_walk_into_hidden_enemy_stops_one_cell_short(arena: Arena) -> None:
    state, _ = arena(ROWS, MEMBERS, forced_rolls=HERO_FIRST)
    state, events = apply(state, MoveChoice(to=(4, 3)))
    hero = state.creatures["hero"]
    assert (hero.position, hero.budget.movement_left_ft) == ((2, 3), 15)
    assert [(event.path, event.feet) for event in events if isinstance(event, Moved)] == [
        ([(1, 2), (1, 3), (2, 3)], 15)
    ]
    assert state.move_in_progress is None
    assert state.pending is not None
    assert (state.pending.kind, state.pending.actor) == ("turn", "hero")


def _without_hidden_enemies(state: GameState, party: str) -> GameState:
    stripped = state.model_copy(deep=True)
    stripped.creatures = {
        creature_id: creature for creature_id, creature in stripped.creatures.items() if knows(state, party, creature)
    }
    return stripped


@pytest.mark.asyncio
@pytest.mark.parametrize("seed", SEEDS)
async def test_reachable_ignores_hidden_enemies(content: ContentDB, seed: int) -> None:
    state, _ = new_game(content, "wolf_ambush", seed=seed)
    policy = BasicPolicy()
    hidden_seen = False
    while state.outcome is None and state.pending is not None:
        pending = state.pending
        actor = state.creatures[pending.actor]
        if pending.kind == "turn":
            hidden_seen |= any(not knows(state, actor.party, creature) for creature in state.creatures.values())
            stripped = _without_hidden_enemies(state, actor.party)
            assert reachable_for(state, actor) == reachable_for(stripped, stripped.creatures[actor.id])
        choice = await policy.choose(party_view(state, actor.party), pending)
        state, _ = apply(state, choice)
    assert hidden_seen
