from collections.abc import Callable

import pytest

from dnd.agents import BasicPolicy
from dnd.engine import apply, party_view
from dnd.engine.choices import (
    AttackChoice,
    Choice,
    MoveChoice,
    OpportunityAttackChoice,
    PendingChoice,
    SimpleChoice,
)
from dnd.engine.events import AttackRolled, Event
from dnd.engine.state import GameState, Sighting
from dnd.engine.view import PartyView
from dnd.server.session import Step, run_session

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


# Column x=8 is a full wall: the right side (x 9-10) is out of sight from the left.
WALLED_ROWS = ["############", "#.......#..#", "#.......#..#", "#.......#..#", "############"]


@pytest.mark.parametrize(
    ("sightings", "expected"),
    [
        ([Sighting(creature="wolf", cell=(6, 1), round=1)], (6, 1)),
        (
            [Sighting(creature="wolf", cell=(6, 1), round=1), Sighting(creature="wolf2", cell=(6, 3), round=2)],
            (6, 3),
        ),
    ],
    ids=["one sighting", "newest sighting wins"],
)
@pytest.mark.asyncio
async def test_policy_moves_toward_last_sighting(
    arena: Arena, sightings: list[Sighting], expected: tuple[int, int]
) -> None:
    members = [*_duel((1, 2), (9, 1)), ("b", "wolf2", "monster", "wolf", (10, 3))]
    state, _ = arena(WALLED_ROWS, members, forced_rolls=[20, 1, 1])
    state.sightings["a"] = sightings
    assert [(seen.creature, seen.cell, seen.round) for seen in party_view(state, "a").last_seen] == [
        (seen.creature, seen.cell, seen.round) for seen in sightings
    ]
    assert await _decide(state) == MoveChoice(to=expected)


class _HideThenWait:
    """Walks behind the wall on its first turn, then only ends turns and declines reactions."""

    def __init__(self, hide_at: tuple[int, int]) -> None:
        self._hide_at: tuple[int, int] | None = hide_at

    async def choose(self, view: PartyView, pending: PendingChoice) -> Choice:
        if pending.kind == "reaction":
            return SimpleChoice(type="decline")
        if self._hide_at is not None:
            hide_at, self._hide_at = self._hide_at, None
            return MoveChoice(to=hide_at)
        return SimpleChoice(type="end_turn")


@pytest.mark.asyncio
async def test_policy_hunts_until_it_finds_the_enemy(arena: Arena) -> None:
    # The wall at x=7 (rows 2-3) hides (8, 3) from the hero at (1, 3).
    rows = ["##########", "#........#", "#......#.#", "#......#.#", "##########"]
    state, _ = arena(rows, _duel((1, 3), (4, 1)), forced_rolls=[1, 20])
    assert state.pending is not None
    assert state.pending.actor == "wolf"
    seen: list[Event] = []

    async def collect(step: Step) -> None:
        seen.extend(step.events)

    final = await run_session(state, {"hero": BasicPolicy(), "wolf": _HideThenWait((8, 3))}, collect)
    assert any(isinstance(event, AttackRolled) and event.actor == "hero" for event in seen)
    assert final.outcome is not None
    assert (final.outcome.result, final.outcome.winner) == ("victory", "a")
