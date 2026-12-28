from collections.abc import Callable

import pytest

from dnd.agents.candidates import MAX_CANDIDATES, Candidate, best_aim, candidate_cells, decode_aim, score_aims
from dnd.engine import apply, party_view
from dnd.engine.choices import AimChoice, AimOption, CastChoice
from dnd.engine.events import Event
from dnd.engine.geometry import GridMap, line_of_sight
from dnd.engine.state import GameState, Sighting
from dnd.engine.view import PartyView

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
    rows = ["#" * 22, *["#" + "." * 20 + "#"] * 10, "#" * 22]
    members = [
        ("a", "hero", "character", "aria", (10, 5)),
        ("b", "wolf_1", "monster", "wolf", (6, 2)),
        ("b", "wolf_2", "monster", "wolf", (14, 2)),
        ("b", "wolf_3", "monster", "wolf", (6, 8)),
        ("b", "wolf_4", "monster", "wolf", (14, 8)),
    ]
    state, _ = arena(rows, members, forced_rolls=HERO_FIRST)
    candidates = _candidates(state)
    cells = [candidate.cell for candidate in candidates]
    assert len(candidates) == MAX_CANDIDATES
    assert len(set(cells)) == len(cells)
    assert [candidate.id for candidate in candidates] == [f"P{index}" for index in range(len(candidates))]
    assert "retreat" in candidates[-1].tags


def test_retreat_cell_that_is_also_an_attack_cell_is_merged(arena: Arena) -> None:
    rows = ["#" * 9, "#.......#", "#" * 9]
    members = [("a", "hero", "character", "aria", (7, 1)), ("b", "bandit", "monster", "bandit", (1, 1))]
    state, _ = arena(rows, members, forced_rolls=MONSTER_FIRST)
    candidates = _candidates(state)
    retreats = [candidate for candidate in candidates if "retreat" in candidate.tags]
    assert [candidate.id for candidate in retreats] == [candidates[-1].id]
    assert "in range of hero with light_crossbow" in retreats[0].tags
    cells = [candidate.cell for candidate in candidates]
    assert len(set(cells)) == len(cells)


def test_candidate_toward_last_sighting(arena: Arena) -> None:
    rows = ["#########", "#...#...#", "#...#...#", "#########"]
    members = [("a", "hero", "character", "aria", (1, 1)), ("b", "wolf", "monster", "wolf", (7, 1))]
    state, _ = arena(rows, members, forced_rolls=HERO_FIRST)
    state.sightings["a"] = [Sighting(creature="wolf", cell=(3, 2), round=1)]
    hunting = [candidate for candidate in _candidates(state) if "toward last seen wolf" in candidate.tags]
    assert [candidate.cell for candidate in hunting] == [(3, 2)]


def test_candidates_stay_within_cap_with_sightings(arena: Arena) -> None:
    # The bottom row (y=12) is sealed off from the main room, so wolf_5 and wolf_6 are out of sight.
    rows = ["#" * 22, *["#" + "." * 20 + "#"] * 10, "#" * 22, "#" + "." * 20 + "#", "#" * 22]
    members = [
        ("a", "hero", "character", "aria", (10, 5)),
        ("b", "wolf_1", "monster", "wolf", (6, 2)),
        ("b", "wolf_2", "monster", "wolf", (14, 2)),
        ("b", "wolf_3", "monster", "wolf", (6, 8)),
        ("b", "wolf_4", "monster", "wolf", (14, 8)),
        ("b", "wolf_5", "monster", "wolf", (1, 12)),
        ("b", "wolf_6", "monster", "wolf", (20, 12)),
    ]
    state, _ = arena(rows, members, forced_rolls=HERO_FIRST)
    state.sightings["a"] = [
        Sighting(creature="wolf_5", cell=(2, 10), round=1),
        Sighting(creature="wolf_6", cell=(18, 10), round=1),
    ]
    candidates = _candidates(state)
    cells = [candidate.cell for candidate in candidates]
    assert len(candidates) == MAX_CANDIDATES
    assert len(set(cells)) == len(cells)
    tags = [tag for candidate in candidates for tag in candidate.tags]
    assert "toward last seen wolf_5" in tags
    assert "toward last seen wolf_6" in tags
    assert "retreat" in candidates[-1].tags


SPELL_ROWS = [
    "##############",
    "#.......#....#",
    "#.......#....#",
    "#.......#....#",
    "#.......#....#",
    "#.......#....#",
    "##############",
]
WREN = ("a", "wren", "character", "wren", (2, 3))
ARIA = ("a", "aria", "character", "aria", (3, 5))


def _wolf(wolf_id: str, at: tuple[int, int]) -> tuple[str, str, str, str, tuple[int, int]]:
    return ("b", wolf_id, "monster", "wolf", at)


def _aim_step(arena: Arena, members: list[tuple[str, str, str, str, tuple[int, int]]]) -> tuple[PartyView, AimOption]:
    state, _ = arena(SPELL_ROWS, members, forced_rolls=[20, *[1] * (len(members) - 1)])
    state, _ = apply(state, CastChoice(spell="shatter", slot=2))
    assert state.pending is not None
    option = next(option for option in state.pending.options if isinstance(option, AimOption))
    return party_view(state, "a"), option


def test_decode_aim_clips_to_the_map_and_drops_blocked_cells() -> None:
    option = AimOption(label="x", name="x", cost="action", spell="shatter", slot=2, template=[(0, 0), (1, 0), (-1, 0)])
    option = option.model_copy(update={"aims": {"0,0": [1], "3,3": []}})
    assert decode_aim(option, "0,0", 5, 5) == {(0, 0)}  # (1, 0) is blocked and (-1, 0) is off the map
    assert decode_aim(option, "3,3", 5, 5) == {(3, 3), (4, 3), (2, 3)}
    assert decode_aim(option, "3,3", 4, 5) == {(3, 3), (2, 3)}
    cone = option.model_copy(update={"template": [], "cells": {"2,2": [(2, 2), (3, 2), (9, 9)]}})
    assert decode_aim(cone, "2,2", 5, 5) == {(2, 2), (3, 2)}


def test_score_aims_counts_enemies_and_allies_and_pins_the_order(arena: Arena) -> None:
    members = [WREN, ARIA, _wolf("wolf_1", (6, 3)), _wolf("wolf_2", (7, 3))]
    view, option = _aim_step(arena, members)
    scores = score_aims(view, option, "wren")
    by_key = {key: (enemies, allies) for key, enemies, allies in scores}
    assert by_key["6,3"] == (2, 0)
    assert by_key["5,5"] == (2, 1)  # both wolves and Aria
    best = [item for item in scores if item[1:] == (2, 0)]
    assert scores[: len(best)] == best
    assert [key for key, _, _ in best] == sorted(key for key, _, _ in best)  # ties sort by key
    assert [key for key, _, _ in scores].index("5,5") >= len(best)  # the same enemies with an ally rank below


def test_best_aim_needs_two_enemies_and_sculpts_allies(arena: Arena) -> None:
    view, option = _aim_step(arena, [WREN, ARIA, _wolf("wolf_1", (6, 3)), _wolf("wolf_2", (7, 3))])
    best = best_aim(view, option, "wren")
    assert best is not None
    assert best[1] == []
    assert best_aim(view, option, "wren", focus="wolf_2") is not None
    single_view, single_option = _aim_step(arena, [WREN, ARIA, _wolf("wolf_1", (6, 3))])
    assert best_aim(single_view, single_option, "wren") is None
    sculpting = option.model_copy(update={"sculpt_max": 1})
    with_ally = best_aim(view, sculpting, "wren", focus="wolf_1")
    assert with_ally is not None
    assert with_ally[1] == []  # the best aim still hits no ally: fewer allies win ties


OPEN_ROOM_ROWS = ["." * 12] * 5
HIDDEN_ALLY_ROWS = [*OPEN_ROOM_ROWS[:2], "...#........", *OPEN_ROOM_ROWS[3:]]
ALLY_BETWEEN_WOLVES = [
    ("a", "wren", "character", "wren", (1, 2)),
    ("a", "aria", "character", "aria", (6, 2)),
    _wolf("wolf_1", (6, 1)),
    _wolf("wolf_2", (6, 3)),
]


@pytest.mark.parametrize(
    ("rows", "expected_sculpt"),
    [(OPEN_ROOM_ROWS, ["aria"]), (HIDDEN_ALLY_ROWS, None)],
    ids=["ally-in-sight", "wall-hides-ally"],
)
def test_best_aim_sculpts_only_allies_in_the_casters_sight(
    arena: Arena, rows: list[str], expected_sculpt: list[str] | None
) -> None:
    state, _ = arena(rows, ALLY_BETWEEN_WOLVES, forced_rolls=[20, 1, 1, 1])
    state, _ = apply(state, CastChoice(spell="shatter", slot=2))
    assert state.pending is not None
    option = next(option for option in state.pending.options if isinstance(option, AimOption))
    best = best_aim(party_view(state, "a"), option, "wren")
    if expected_sculpt is None:
        assert best is None  # every aim on both wolves hits Aria, and Wren cannot see her to sculpt her
        return
    assert best is not None
    assert best[1] == expected_sculpt
    apply(state, AimChoice(at=best[0], sculpt=best[1]))  # legal: raises IllegalChoice otherwise
