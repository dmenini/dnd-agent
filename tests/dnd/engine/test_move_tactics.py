from collections.abc import Callable

import pytest

from dnd.content import Cell
from dnd.engine import preview_move
from dnd.engine.choices import AttackMode, MoveOption
from dnd.engine.events import Event
from dnd.engine.options import turn_options
from dnd.engine.state import GameState

Arena = Callable[..., tuple[GameState, list[Event]]]

OPEN_ROWS = ["#########", "#.......#", "#.......#", "#.......#", "#.......#", "#########"]
WALLED_ROWS = ["#######", "#.....#", "#.###.#", "#.....#", "#######"]
HERO_FIRST = [20, 1]


def _move_option(state: GameState, actor_id: str) -> MoveOption:
    return next(option for option in turn_options(state, state.creatures[actor_id]) if isinstance(option, MoveOption))


def test_cell_that_leaves_reach_lists_provoker(arena: Arena) -> None:
    state, _ = arena(
        OPEN_ROWS,
        [("a", "hero", "character", "aria", (2, 2)), ("b", "bandit_1", "monster", "bandit", (3, 2))],
        forced_rolls=HERO_FIRST,
    )
    move = _move_option(state, "hero")
    assert move.tactics["1,2"].provokes == ["bandit_1"]
    assert "2,1" not in move.tactics
    assert move.tactics["1,2"].provokes == preview_move(state, "hero", (1, 2)).provokes


def test_pack_tactics_cell_has_advantage(arena: Arena) -> None:
    state, _ = arena(
        OPEN_ROWS,
        [
            ("a", "hero", "character", "aria", (1, 1)),
            ("b", "wolf_1", "monster", "wolf", (6, 3)),
            ("b", "wolf_2", "monster", "wolf", (2, 2)),
        ],
        forced_rolls=[1, 20, 1],
    )
    assert state.pending is not None
    assert state.pending.actor == "wolf_1"
    move = _move_option(state, "wolf_1")
    bite = AttackMode(attack="bite", target="hero", mode="advantage")
    adjacent_to_hero: list[Cell] = [(1, 2), (2, 1)]
    for x, y in adjacent_to_hero:
        assert bite in move.tactics[f"{x},{y}"].attack_modes
    assert "6,3" not in move.tactics


def test_hidden_enemy_not_in_tactics(arena: Arena) -> None:
    state, _ = arena(
        WALLED_ROWS,
        [("a", "hero", "character", "aria", (1, 1)), ("b", "wolf", "monster", "wolf", (3, 3))],
        forced_rolls=HERO_FIRST,
    )
    assert _move_option(state, "hero").tactics == {}


def test_tactics_do_not_change_state(arena: Arena) -> None:
    state, _ = arena(
        OPEN_ROWS,
        [("a", "hero", "character", "aria", (2, 2)), ("b", "bandit_1", "monster", "bandit", (3, 2))],
        forced_rolls=HERO_FIRST,
    )
    before = state.model_dump()
    turn_options(state, state.creatures["hero"])
    assert state.model_dump() == before


@pytest.mark.parametrize("cell", [(1, 1), (1, 2), (2, 3), (1, 3)])
def test_provokes_match_preview_move(arena: Arena, cell: Cell) -> None:
    state, _ = arena(
        OPEN_ROWS,
        [("a", "hero", "character", "aria", (2, 2)), ("b", "bandit_1", "monster", "bandit", (3, 2))],
        forced_rolls=HERO_FIRST,
    )
    key = f"{cell[0]},{cell[1]}"
    tactics = _move_option(state, "hero").tactics.get(key)
    assert (tactics.provokes if tactics else []) == preview_move(state, "hero", cell).provokes


def test_current_cell_has_attack_modes(arena: Arena) -> None:
    state, _ = arena(
        OPEN_ROWS,
        [
            ("a", "hero", "character", "aria", (1, 1)),
            ("b", "wolf_1", "monster", "wolf", (6, 3)),
            ("b", "wolf_2", "monster", "wolf", (2, 2)),
        ],
        forced_rolls=[1, 20, 1],
    )
    assert state.pending is not None
    assert state.pending.actor == "wolf_1"
    state.creatures["wolf_1"].position = (1, 2)
    entry = _move_option(state, "wolf_1").tactics["1,2"]
    assert AttackMode(attack="bite", target="hero", mode="advantage") in entry.attack_modes
    assert entry.provokes == []
