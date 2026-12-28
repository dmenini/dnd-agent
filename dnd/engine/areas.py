"""Area shapes on the grid: sphere, cube and cone templates, lines, and what a wall leaves of them."""

import functools
from typing import Literal, get_args

from dnd.content.schema.common import AreaShape, Cell
from dnd.engine.geometry import FEET_PER_SQUARE, NEIGHBOR_ORDER, GridMap, line_of_sight, walls_in_box

Direction = Literal["n", "ne", "e", "se", "s", "sw", "w", "nw"]
DIRECTIONS: tuple[Direction, ...] = get_args(Direction)
_STEP_BY_DIRECTION: dict[str, Cell] = dict(zip(DIRECTIONS, NEIGHBOR_ORDER, strict=True))


def _direction_step(direction: Direction | None) -> Cell:
    if direction is None:
        msg = "this shape needs a direction"
        raise ValueError(msg)
    return _STEP_BY_DIRECTION[direction]


def _sphere(steps: int) -> list[Cell]:
    return [(x, y) for y in range(-steps, steps + 1) for x in range(-steps, steps + 1)]


def _cube(steps: int, direction: Direction | None) -> list[Cell]:
    """A square next to the caster: centered on the near side for a cardinal direction, at the corner for a diagonal."""
    step_x, step_y = _direction_step(direction)
    ahead = range(1, steps + 1)
    side = range(-(steps // 2), steps - steps // 2)
    if step_x != 0 and step_y != 0:
        return [(step_x * x, step_y * y) for y in ahead for x in ahead]
    if step_y == 0:
        return [(step_x * x, y) for y in side for x in ahead]
    return [(x, step_y * y) for y in ahead for x in side]


def _cone(steps: int, direction: Direction | None) -> list[Cell]:
    """Cells within `steps` squares whose centers lie within atan(1/2) of the direction, edges included.

    The SRD cone is as wide as it is long, so its half-angle is atan(1/2). The test is exact: 4 * cross^2 <= dot^2.
    """
    step_x, step_y = _direction_step(direction)
    cells: list[Cell] = []
    for y in range(-steps, steps + 1):
        for x in range(-steps, steps + 1):
            along = x * step_x + y * step_y
            across = x * step_y - y * step_x
            if along > 0 and 4 * across**2 <= along**2:
                cells.append((x, y))
    return cells


@functools.lru_cache(maxsize=256)
def template(shape: AreaShape, size_ft: int, direction: Direction | None) -> tuple[Cell, ...]:
    """Offsets from the origin cell. A sphere includes the origin. A cube or cone starts next to the caster."""
    steps = size_ft // FEET_PER_SQUARE
    if shape == "sphere":
        return tuple(_sphere(steps))
    if shape == "cube":
        return tuple(_cube(steps, direction))
    if shape == "cone":
        return tuple(_cone(steps, direction))
    msg = f"unknown area shape {shape!r}"
    raise ValueError(msg)


@functools.lru_cache(maxsize=256)
def _extent(shape: AreaShape, size_ft: int, direction: Direction | None) -> tuple[Cell, Cell]:
    """The corners of the bounding box of a template and its origin, as offsets."""
    offsets = [(0, 0), *template(shape, size_ft, direction)]
    xs, ys = [x for x, _ in offsets], [y for _, y in offsets]
    return (min(xs), min(ys)), (max(xs), max(ys))


def line_cells(grid: GridMap, origin: Cell, toward: Cell, length_ft: int) -> tuple[Cell, ...]:
    """Bresenham from origin through `toward` and on, for length/5 cells. Stops before the first wall."""
    delta_x, delta_y = toward[0] - origin[0], toward[1] - origin[1]
    if (delta_x, delta_y) == (0, 0):
        return ()
    abs_x, abs_y = abs(delta_x), abs(delta_y)
    step_x = 1 if delta_x > 0 else -1
    step_y = 1 if delta_y > 0 else -1
    x, y = origin
    error = abs_x - abs_y
    cells: list[Cell] = []
    for _ in range(length_ft // FEET_PER_SQUARE):
        double_error = 2 * error
        if double_error > -abs_y:
            error -= abs_y
            x += step_x
        if double_error < abs_x:
            error += abs_x
            y += step_y
        if not grid.is_floor((x, y)):
            break
        cells.append((x, y))
    return tuple(cells)


@functools.lru_cache(maxsize=1 << 14)
def area_cells(
    grid: GridMap, shape: AreaShape, size_ft: int, origin: Cell, direction: Direction | None
) -> frozenset[Cell]:
    """Template cells that are floor and in clear line of sight from the origin."""
    cells = [(origin[0] + offset_x, origin[1] + offset_y) for offset_x, offset_y in template(shape, size_ft, direction)]
    (left, top), (right, bottom) = _extent(shape, size_ft, direction)
    corners = (origin[0] + left, origin[1] + top), (origin[0] + right, origin[1] + bottom)
    if walls_in_box(grid, *corners) == 0:  # no wall in the area and the origin: no line from the origin is blocked
        width, height = grid.width, grid.height
        return frozenset(cell for cell in cells if 0 <= cell[0] < width and 0 <= cell[1] < height)
    return frozenset(cell for cell in cells if grid.is_floor(cell) and line_of_sight(grid, origin, cell))


def blocked_indexes(
    grid: GridMap, shape: AreaShape, size_ft: int, origin: Cell, direction: Direction | None
) -> list[int]:
    """Indexes into `template(...)` of cells on the map that are not in `area_cells`.

    Cells off the map are left out: a client drops them by clipping to the map bounds.
    """
    (left, top), (right, bottom) = _extent(shape, size_ft, direction)
    if walls_in_box(grid, (origin[0] + left, origin[1] + top), (origin[0] + right, origin[1] + bottom)) == 0:
        return []  # no wall in the area: every cell on the map is hit
    hit = area_cells(grid, shape, size_ft, origin, direction)
    blocked = []
    for index, (offset_x, offset_y) in enumerate(template(shape, size_ft, direction)):
        cell = (origin[0] + offset_x, origin[1] + offset_y)
        if 0 <= cell[0] < grid.width and 0 <= cell[1] < grid.height and cell not in hit:
            blocked.append(index)
    return blocked
