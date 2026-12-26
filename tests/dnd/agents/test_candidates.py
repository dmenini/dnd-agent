from collections.abc import Callable

import pytest

from dnd.agents.candidates import MAX_CANDIDATES, Candidate, candidate_cells
from dnd.engine import party_view
from dnd.engine.events import Event
from dnd.engine.geometry import GridMap, line_of_sight
from dnd.engine.state import GameState

Arena = Callable[..., tuple[GameState, list[Event]]]

OPEN_ROWS = ["#########", "#.......#", "#.......#", "#.......#", "#.......#", "#########"]
WIDE_ROWS = ["#" * 22, "#" + "." * 20 + "#", "#" + "." * 20 + "#", "#" * 22]
HERO_FIRST = [20, 1]
MONSTER_FIRST = [1, 20]

DUEL = [("a", "hero", "character", "aria", (2, 2)), ("b", "wolf", "monster", "wolf", (3, 2))]
PACK = [
    ("a", "hero", "character", "aria", (1, 1)),
    ("b", "wolf_1", "monster", "wolf", (6, 3)),
    ("b", "wolf_2", "monster", "wolf", (2, 2)),
]
ARCHER = [("a", "hero", "character", "aria", (1, 1)), ("b", "bandit", "monster", "bandit", (15, 1))]


def _candidates(state: GameState) -> list[Candidate]:
    assert state.pending is not None
    actor = state.creatures[state.pending.actor]
    view = party_view(state, actor.party)
    return candidate_cells(view, state.pending, actor.id)


def test_candidates_include_stay_and_retreat(arena: Arena) -> None:
    state, _ = arena(OPEN_ROWS, DUEL, forced_rolls=HERO_FIRST)
    candidates = _candidates(state)
    assert candidates[0].id == "P0"
    assert candidates[0].cell == (2, 2)
    assert candidates[0].feet == 0
    assert "stay" in candidates[0].tags
    retreats = [candidate for candidate in candidates if "retreat" in candidate.tags]
    assert len(retreats) == 1
    assert retreats[0].cell == (7, 1)  # farthest from the wolf, ties by feet then row-major


def test_no_enemy_visible_means_no_retreat(arena: Arena) -> None:
    rows = ["#########", "#...#...#", "#...#...#", "#########"]
    state, _ = arena(rows, [("a", "hero", "character", "aria", (1, 1)), ("b", "wolf", "monster", "wolf", (7, 1))])
    candidates = _candidates(state)
    assert all("retreat" not in candidate.tags for candidate in candidates)


@pytest.mark.parametrize(
    ("rows", "members", "rolls", "actor", "tag"),
    [
        (OPEN_ROWS, DUEL, HERO_FIRST, "hero", "0 ft"),
        (OPEN_ROWS, DUEL, HERO_FIRST, "hero", "adjacent to wolf"),
        (OPEN_ROWS, DUEL, HERO_FIRST, "hero", "5 ft from wolf"),
        (OPEN_ROWS, DUEL, HERO_FIRST, "hero", "in range of wolf with longsword"),
        (OPEN_ROWS, DUEL, HERO_FIRST, "hero", "provokes OA from wolf"),
        (OPEN_ROWS, PACK, [1, 20, 1], "wolf_1", "advantage on hero with bite"),
        (WIDE_ROWS, ARCHER, MONSTER_FIRST, "bandit", "in range of hero with light_crossbow"),
    ],
)
def test_candidate_tags(arena: Arena, rows: list[str], members: list, rolls: list[int], actor: str, tag: str) -> None:  # type: ignore[type-arg]
    state, _ = arena(rows, members, forced_rolls=rolls)
    assert state.pending is not None
    assert state.pending.actor == actor
    assert any(tag in candidate.tags for candidate in _candidates(state))


def test_ranged_attack_needs_line_of_sight(arena: Arena) -> None:
    rows = ["#" * 22, "#" + "." * 20 + "#", "#" + "." * 9 + "#" + "." * 10 + "#", "#" + "." * 20 + "#", "#" * 22]
    members = [("a", "hero", "character", "aria", (1, 1)), ("b", "bandit", "monster", "bandit", (19, 1))]
    state, _ = arena(rows, members, forced_rolls=MONSTER_FIRST)
    grid = GridMap.from_rows(rows)
    candidates = _candidates(state)
    tag = "in range of hero with light_crossbow"
    ranged = [candidate for candidate in candidates if tag in candidate.tags]
    assert ranged
    assert all(line_of_sight(grid, candidate.cell, (1, 1)) for candidate in ranged)
    blocked = [candidate for candidate in candidates if not line_of_sight(grid, candidate.cell, (1, 1))]
    assert all(tag not in candidate.tags for candidate in blocked)


def test_candidates_capped_and_unique(arena: Arena) -> None:
    members = [
        ("a", "hero", "character", "aria", (10, 2)),
        ("b", "wolf_1", "monster", "wolf", (2, 1)),
        ("b", "wolf_2", "monster", "wolf", (18, 1)),
        ("b", "wolf_3", "monster", "wolf", (2, 2)),
        ("b", "wolf_4", "monster", "wolf", (18, 2)),
    ]
    state, _ = arena(WIDE_ROWS, members, forced_rolls=HERO_FIRST)
    candidates = _candidates(state)
    cells = [candidate.cell for candidate in candidates]
    assert len(candidates) <= MAX_CANDIDATES
    assert len(set(cells)) == len(cells)
    assert [candidate.id for candidate in candidates] == [f"P{index}" for index in range(len(candidates))]
    assert any("retreat" in candidate.tags for candidate in candidates)
