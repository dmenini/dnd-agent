import copy
import itertools

import pytest
from pydantic import ValidationError

from dnd.content.schema.common import Cell
from dnd.engine.geometry import GridMap, distance_ft, find_path, line_of_sight, reachable_cells

ROWS = ["#####", "#...#", "#.#.#", "#...#", "#####"]


def flat_cost(from_cell: Cell, to_cell: Cell) -> tuple[int, int] | None:
    return (0, 5)


@pytest.mark.parametrize(("a", "b", "feet"), [((1, 1), (1, 1), 0), ((1, 1), (3, 3), 10), ((0, 0), (4, 1), 20)])
def test_distance_ft(a: Cell, b: Cell, feet: int) -> None:
    assert distance_ft(a, b) == feet


def test_from_rows_and_is_floor() -> None:
    grid = GridMap.from_rows(ROWS)
    assert (grid.width, grid.height) == (5, 5)
    assert grid.is_floor((1, 1))
    assert not grid.is_floor((2, 2))
    assert not grid.is_floor((-1, 1))
    assert not grid.is_floor((5, 1))


@pytest.mark.parametrize(
    ("a", "b", "visible"), [((1, 1), (3, 1), True), ((1, 2), (3, 2), False), ((1, 1), (3, 3), False)]
)
def test_line_of_sight(a: Cell, b: Cell, visible: bool) -> None:
    assert line_of_sight(GridMap.from_rows(ROWS), a, b) is visible


def test_line_of_sight_is_symmetric() -> None:
    grid = GridMap.from_rows(ROWS)
    floor = [(x, y) for x in range(grid.width) for y in range(grid.height) if grid.is_floor((x, y))]
    for a, b in itertools.permutations(floor, 2):
        assert line_of_sight(grid, a, b) == line_of_sight(grid, b, a)


def test_no_corner_cutting() -> None:
    grid = GridMap.from_rows(["####", "#..#", "#.##", "####"])
    result = find_path(grid, (1, 2), (2, 1), flat_cost)
    assert result is not None
    path, _, feet = result
    assert path == [(1, 1), (2, 1)]
    assert feet == 10


def test_path_prefers_fewer_provocations() -> None:
    grid = GridMap.from_rows(["#####", "#...#", "#...#", "#####"])

    def cost(from_cell: Cell, to_cell: Cell) -> tuple[int, int] | None:
        return (1 if to_cell == (2, 1) else 0, 5)

    result = find_path(grid, (1, 1), (3, 1), cost)
    assert result is not None
    path, provocations, _ = result
    assert provocations == 0
    assert (2, 1) not in path


@pytest.mark.parametrize(
    ("budget_ft", "expected"), [(None, (0, 20)), (20, (0, 20)), (15, (1, 10)), (10, (1, 10)), (5, None)]
)
def test_budget_trades_provocations_for_feet(budget_ft: int | None, expected: tuple[int, int] | None) -> None:
    grid = GridMap.from_rows(["#####", "#...#", "#...#", "#...#", "#####"])

    def cost(from_cell: Cell, to_cell: Cell) -> tuple[int, int] | None:
        return (1 if to_cell in {(2, 1), (2, 2)} else 0, 5)

    result = find_path(grid, (1, 1), (3, 1), cost, budget_ft=budget_ft)
    assert (result[1:] if result else None) == expected


def test_path_to_self_is_empty() -> None:
    grid = GridMap.from_rows(ROWS)
    assert find_path(grid, (1, 1), (1, 1), flat_cost) == ([], 0, 0)


def test_forbidden_steps_are_skipped() -> None:
    grid = GridMap.from_rows(["#####", "#...#", "#...#", "#####"])

    def cost(from_cell: Cell, to_cell: Cell) -> tuple[int, int] | None:
        return None if to_cell == (2, 1) else (0, 5)

    result = find_path(grid, (1, 1), (3, 1), cost)
    assert result is not None
    assert (2, 1) not in result[0]


def test_unreachable_goal_returns_none() -> None:
    grid = GridMap.from_rows(["#####", "#.#.#", "#####"])
    assert find_path(grid, (1, 1), (3, 1), flat_cost) is None
    assert find_path(grid, (1, 1), (2, 1), flat_cost) is None


def test_reachable_cells_respects_budget() -> None:
    grid = GridMap.from_rows(ROWS)
    assert reachable_cells(grid, (1, 1), 5, flat_cost) == {(2, 1): 5, (1, 2): 5}


def test_reachable_cells_no_corner_cutting_and_forbidden() -> None:
    grid = GridMap.from_rows(["####", "#..#", "#.##", "####"])
    assert reachable_cells(grid, (1, 2), 5, flat_cost) == {(1, 1): 5}
    assert reachable_cells(grid, (1, 2), 10, flat_cost) == {(1, 1): 5, (2, 1): 10}


def test_grid_survives_deep_copy_as_same_object() -> None:
    grid = GridMap.from_rows(["###", "#.#", "###"])
    assert copy.deepcopy(grid) is grid


def test_grid_is_frozen() -> None:
    grid = GridMap.from_rows(["#.."])
    with pytest.raises(ValidationError):
        grid.width = 5


def test_line_of_sight_is_cached() -> None:
    grid = GridMap.from_rows([".....", "..#..", "....."])
    line_of_sight.cache_clear()
    assert line_of_sight(grid, (0, 1), (4, 1)) is False
    assert line_of_sight(grid, (0, 1), (4, 1)) is False
    assert line_of_sight.cache_info().hits == 1


def test_concealed_cell_is_floor_and_clear() -> None:
    grid = GridMap.from_rows(["#####", "#.,.#", "#####"])
    assert grid.is_floor((2, 1))
    assert grid.is_concealed((2, 1))
    assert not grid.is_concealed((1, 1))
    assert line_of_sight(grid, (1, 1), (3, 1))
