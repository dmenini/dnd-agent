from collections.abc import Callable

import pytest

from dnd.agents import BasicPolicy
from dnd.engine import apply, party_view
from dnd.engine.choices import AttackChoice, MoveChoice, OpportunityAttackChoice, SimpleChoice
from dnd.engine.events import Event
from dnd.engine.state import GameState

Arena = Callable[..., tuple[GameState, list[Event]]]

ROWS = ["############", "#..........#", "#..........#", "#..........#", "############"]
HERO_FIRST = [20, 1]


def _duel(hero_at: tuple[int, int], wolf_at: tuple[int, int]) -> list[tuple[str, str, str, str, tuple[int, int]]]:
    return [("a", "hero", "character", "aria", hero_at), ("b", "wolf", "monster", "wolf", wolf_at)]


async def _decide(state: GameState) -> object:
    assert state.pending is not None
    actor = state.creatures[state.pending.actor]
    return await BasicPolicy().choose(party_view(state, actor.party), state.pending)


@pytest.mark.asyncio
async def test_policy_attacks_nearest(arena: Arena) -> None:
    members = [*_duel((3, 2), (4, 2)), ("b", "wolf2", "monster", "wolf", (6, 2))]
    state, _ = arena(ROWS, members, forced_rolls=HERO_FIRST)
    choice = await _decide(state)
    assert isinstance(choice, AttackChoice)
    assert choice.target == "wolf"


@pytest.mark.asyncio
async def test_policy_moves_toward_enemy(arena: Arena) -> None:
    state, _ = arena(ROWS, _duel((1, 2), (9, 2)), forced_rolls=HERO_FIRST)
    choice = await _decide(state)
    assert isinstance(choice, MoveChoice)
    assert choice.to == (7, 1)  # ties on distance and feet go to the lowest y


@pytest.mark.asyncio
async def test_policy_ends_turn_when_nothing_to_do(arena: Arena) -> None:
    # Wolf is walled off, so no attack is possible and no move gets closer.
    rows = ["#########", "#...#...#", "#...#...#", "#########"]
    state, _ = arena(rows, _duel((1, 1), (7, 1)), forced_rolls=HERO_FIRST)
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    choice = await _decide(state)
    assert choice == SimpleChoice(type="end_turn")


@pytest.mark.asyncio
async def test_policy_takes_opportunity_attack(arena: Arena) -> None:
    state, _ = arena(ROWS, _duel((3, 2), (4, 2)), forced_rolls=HERO_FIRST)
    state, _ = apply(state, MoveChoice(to=(1, 2)))
    assert state.pending is not None
    assert state.pending.kind == "reaction"
    choice = await _decide(state)
    assert choice == OpportunityAttackChoice(attack="bite", target="hero")
