import pytest

from dnd.content.schema.common import AreaShape, Cell
from dnd.engine.areas import DIRECTIONS, Direction, area_cells, blocked_indexes, line_cells, template
from dnd.engine.geometry import NEIGHBOR_ORDER, GridMap

# C = caster at (0, 2), x = hit. 7 cells: 1 + 3 + 3 across the three columns.
CONE_EAST_15 = [
    "....",
    "..xx",
    "Cxxx",
    "..xx",
    "....",
]
# C = caster at (0, 0). 9 cells: a 3x3 block on the diagonal.
CONE_SOUTHEAST_15 = [
    "C...",
    ".xxx",
    ".xxx",
    ".xxx",
]
BLOCKING_GRID = GridMap.from_rows(
    [
        ".........",
        "....#....",
        "...#.....",
        ".........",
        "....#....",
        ".........",
        ".........",
    ]
)


def _draw(cells: set[Cell], caster: Cell, rows: int, cols: int) -> list[str]:
    return [
        "".join("C" if (x, y) == caster else "x" if (x, y) in cells else "." for x in range(cols)) for y in range(rows)
    ]


@pytest.mark.parametrize(
    ("direction", "caster", "expected"),
    [("e", (0, 2), CONE_EAST_15), ("se", (0, 0), CONE_SOUTHEAST_15)],
)
def test_cone_templates(direction: Direction, caster: Cell, expected: list[str]) -> None:
    cells = {(caster[0] + dx, caster[1] + dy) for dx, dy in template("cone", 15, direction)}
    assert len(cells) == (7 if direction == "e" else 9)
    assert _draw(cells, caster, len(expected), len(expected[0])) == expected


def test_directions_follow_neighbor_order() -> None:
    assert len(DIRECTIONS) == len(NEIGHBOR_ORDER)
    assert [template("cube", 5, direction)[0] for direction in DIRECTIONS] == list(NEIGHBOR_ORDER)


def test_sphere_10ft_is_5x5_square() -> None:
    cells = template("sphere", 10, None)
    assert len(cells) == 25
    assert (0, 0) in cells


@pytest.mark.parametrize(
    ("direction", "expected_x", "expected_y"),
    [("e", range(1, 4), range(-1, 2)), ("se", range(1, 4), range(1, 4)), ("n", range(-1, 2), range(-3, 0))],
)
def test_cube_from_self_excludes_caster(direction: Direction, expected_x: range, expected_y: range) -> None:
    cells = set(template("cube", 15, direction))
    assert cells == {(x, y) for x in expected_x for y in expected_y}
    assert (0, 0) not in cells


def test_wall_blocks_area_cells_behind_it() -> None:
    grid = GridMap.from_rows(["....#..", "....#..", "....#..", "....#..", "....#.."])
    cells = area_cells(grid, "sphere", 15, (2, 2), None)
    assert (4, 2) not in cells  # the wall itself
    assert (5, 2) not in cells  # behind the wall
    assert {(2, 2), (3, 2), (0, 0)} <= cells


def test_area_cells_drops_cells_outside_the_map() -> None:
    grid = GridMap.from_rows(["...", "...", "..."])
    assert area_cells(grid, "sphere", 10, (0, 0), None) == frozenset((x, y) for x in range(3) for y in range(3))


def test_line_stops_at_wall() -> None:
    grid = GridMap.from_rows(["......#...."])
    assert line_cells(grid, (0, 0), (1, 0), 100) == ((1, 0), (2, 0), (3, 0), (4, 0), (5, 0))


def test_line_runs_past_the_target_for_its_full_length() -> None:
    grid = GridMap.from_rows(["..........", "..........", ".........."])
    assert line_cells(grid, (0, 0), (1, 1), 15) == ((1, 1), (2, 2))
    assert line_cells(grid, (0, 1), (1, 1), 20) == ((1, 1), (2, 1), (3, 1), (4, 1))


def test_line_toward_own_cell_is_empty() -> None:
    assert line_cells(GridMap.from_rows(["..."]), (1, 0), (1, 0), 30) == ()


@pytest.mark.parametrize(
    ("shape", "size", "direction", "origin"),
    [
        ("sphere", 15, None, (3, 3)),
        ("sphere", 15, None, (1, 1)),  # part of the sphere is off the map
        ("cone", 15, "e", (1, 3)),
        ("cube", 15, "se", (1, 1)),
    ],
)
def test_blocked_indexes_match_area_cells(
    shape: AreaShape, size: int, direction: Direction | None, origin: Cell
) -> None:
    offsets = template(shape, size, direction)
    blocked = blocked_indexes(BLOCKING_GRID, shape, size, origin, direction)
    assert blocked
    assert blocked == sorted(blocked)
    decoded = frozenset(
        cell
        for index, (dx, dy) in enumerate(offsets)
        if index not in set(blocked)
        and 0 <= (cell := (origin[0] + dx, origin[1] + dy))[0] < BLOCKING_GRID.width
        and 0 <= cell[1] < BLOCKING_GRID.height
    )
    assert decoded == area_cells(BLOCKING_GRID, shape, size, origin, direction)


def _quarter_turn(cells: tuple[Cell, ...]) -> set[Cell]:
    """Rotate offsets a quarter turn clockwise on screen (y grows downward): east becomes south."""
    return {(-y, x) for x, y in cells}


@pytest.mark.parametrize("shape", ["cone", "cube"])
@pytest.mark.parametrize("index", range(len(DIRECTIONS)))
def test_shapes_turn_with_their_direction(shape: AreaShape, index: int) -> None:
    turned = DIRECTIONS[(index + 2) % len(DIRECTIONS)]
    assert set(template(shape, 15, turned)) == _quarter_turn(template(shape, 15, DIRECTIONS[index]))


@pytest.mark.parametrize(
    ("shape", "direction", "message"),
    [("cone", None, "needs a direction"), ("cube", None, "needs a direction"), ("hexagon", "e", "unknown area shape")],
)
def test_template_rejects_bad_input(shape: AreaShape, direction: Direction | None, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        template(shape, 15, direction)
