from collections.abc import Callable

import pytest

from dnd.content import Cell
from dnd.engine import preview_move
from dnd.engine.choices import AttackMode, AttackOption, MoveOption
from dnd.engine.events import Event
from dnd.engine.options import turn_options
from dnd.engine.state import ActiveCondition, GameState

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


# Row 2 has a wall at (1, 2), so the bandit at (1, 1) cannot see the hero at (1, 3).
FOGGED_ROWS = ["#########", "#.......#", "##......#", "#.......#", "#########"]
BANDIT_FIRST = [20, 1, 1]


def _ranged_tactics(arena: Arena) -> MoveOption:
    state, _ = arena(
        FOGGED_ROWS,
        [
            ("b", "bandit_1", "monster", "bandit", (1, 1)),
            ("a", "seen", "character", "aria", (7, 1)),
            ("a", "hidden", "character", "aria", (1, 3)),
        ],
        forced_rolls=BANDIT_FIRST,
    )
    assert state.pending is not None
    assert state.pending.actor == "bandit_1"
    return _move_option(state, "bandit_1")


def test_shot_next_to_a_known_hostile_has_disadvantage(arena: Arena) -> None:
    move = _ranged_tactics(arena)
    shot = AttackMode(attack="light_crossbow", target="seen", mode="disadvantage")
    assert shot in move.tactics["6,1"].attack_modes
    assert "1,1" not in move.tactics


def test_hidden_hostile_does_not_add_disadvantage(arena: Arena) -> None:
    move = _ranged_tactics(arena)
    assert "2,2" not in move.tactics


MELEE_PAIR = [("a", "hero", "character", "aria", (2, 2)), ("b", "wolf", "monster", "wolf", (3, 2))]
ARCHER_PAIR = [("a", "archer", "character", "bram", (2, 2)), ("b", "wolf", "monster", "wolf", (3, 2))]


def _attack_options(state: GameState, actor_id: str) -> list[AttackOption]:
    options = turn_options(state, state.creatures[actor_id])
    return [option for option in options if isinstance(option, AttackOption)]


def test_attack_option_has_advantage_on_prone_target(arena: Arena) -> None:
    state, _ = arena(OPEN_ROWS, MELEE_PAIR, forced_rolls=HERO_FIRST)
    state.creatures["wolf"].conditions.append(ActiveCondition(condition="prone", source="t", expires="never"))
    (option,) = _attack_options(state, "hero")
    assert option.modes == {"wolf": "advantage"}


def test_attack_option_ranged_in_melee_has_disadvantage(arena: Arena) -> None:
    state, _ = arena(OPEN_ROWS, ARCHER_PAIR, forced_rolls=HERO_FIRST)
    longbow = next(option for option in _attack_options(state, "archer") if option.attack == "longbow")
    assert longbow.modes == {"wolf": "disadvantage"}


def test_attack_option_normal_mode_is_omitted(arena: Arena) -> None:
    state, _ = arena(OPEN_ROWS, MELEE_PAIR, forced_rolls=HERO_FIRST)
    (option,) = _attack_options(state, "hero")
    assert option.modes == {}


def test_attack_option_mode_matches_tactics_at_current_cell(arena: Arena) -> None:
    state, _ = arena(OPEN_ROWS, ARCHER_PAIR, forced_rolls=HERO_FIRST)
    state.creatures["wolf"].conditions.append(ActiveCondition(condition="prone", source="t", expires="never"))
    options = _attack_options(state, "archer")
    own_cell = state.creatures["archer"].position
    tactics = _move_option(state, "archer").tactics[f"{own_cell[0]},{own_cell[1]}"]
    seen = 0
    for option in options:
        for target, mode in option.modes.items():
            assert AttackMode(attack=option.attack, target=target, mode=mode) in tactics.attack_modes
            seen += 1
    assert seen
