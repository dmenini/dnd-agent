"""Grid geometry: distances, line of sight and pathfinding on a 5 ft square grid."""

import functools
import heapq
import itertools
from collections.abc import Callable, Iterator
from typing import Protocol, Self

from pydantic import BaseModel, ConfigDict

from dnd.content.schema.common import Cell

FEET_PER_SQUARE = 5

# N, NE, E, SE, S, SW, W, NW
NEIGHBOR_ORDER = ((0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1))


class GridMap(BaseModel):
    """Immutable grid. Deep copies return the same object, so geometry caches keyed on it stay valid."""

    model_config = ConfigDict(frozen=True)

    width: int
    height: int
    walls: frozenset[Cell]
    concealed: frozenset[Cell] = frozenset()

    def __deepcopy__(self, memo: dict[int, object] | None = None) -> Self:
        return self

    @classmethod
    def from_rows(cls, rows: list[str]) -> Self:
        walls = frozenset((x, y) for y, row in enumerate(rows) for x, char in enumerate(row) if char == "#")
        concealed = frozenset((x, y) for y, row in enumerate(rows) for x, char in enumerate(row) if char == ",")
        return cls(width=max((len(row) for row in rows), default=0), height=len(rows), walls=walls, concealed=concealed)

    def is_concealed(self, cell: Cell) -> bool:
        """Concealed floor (`,`) is floor that hides a creature standing in it."""
        return cell in self.concealed

    def is_floor(self, cell: Cell) -> bool:
        x, y = cell
        return 0 <= x < self.width and 0 <= y < self.height and cell not in self.walls


class StepCost(Protocol):
    def __call__(self, from_cell: Cell, to_cell: Cell) -> tuple[int, int] | None:
        """Return (provocations, feet) for one step, or None if the step is forbidden."""
        ...


def distance_ft(a: Cell, b: Cell) -> int:
    return FEET_PER_SQUARE * max(abs(a[0] - b[0]), abs(a[1] - b[1]))


def _interior_cells(a: Cell, b: Cell) -> list[Cell]:
    """Bresenham line from a to b, excluding both endpoints."""
    x, y = a
    dx, dy = abs(b[0] - x), abs(b[1] - y)
    step_x = 1 if b[0] > x else -1
    step_y = 1 if b[1] > y else -1
    error = dx - dy
    cells: list[Cell] = []
    while (x, y) != b:
        double_error = 2 * error
        if double_error > -dy:
            error -= dy
            x += step_x
        if double_error < dx:
            error += dx
            y += step_y
        if (x, y) != b:
            cells.append((x, y))
    return cells


def _clear(grid: GridMap, a: Cell, b: Cell) -> bool:
    return not any(cell in grid.walls for cell in _interior_cells(a, b))


@functools.lru_cache(maxsize=16)
def _wall_sums(grid: GridMap) -> tuple[tuple[int, ...], ...]:
    """Summed-area table of walls: `sums[y][x]` counts the walls with coordinates below (x, y). Cached, so immutable."""
    sums = [[0] * (grid.width + 1) for _ in range(grid.height + 1)]
    for y in range(grid.height):
        row_count = 0
        for x in range(grid.width):
            row_count += (x, y) in grid.walls
            sums[y + 1][x + 1] = sums[y][x + 1] + row_count
    return tuple(tuple(row) for row in sums)


def walls_in_box(grid: GridMap, a: Cell, b: Cell) -> int:
    """The number of walls in the rectangle with corners a and b, both included. Cells off the grid count as none."""
    left, right = max(0, min(a[0], b[0])), min(grid.width - 1, max(a[0], b[0]))
    top, bottom = max(0, min(a[1], b[1])), min(grid.height - 1, max(a[1], b[1]))
    if left > right or top > bottom:
        return 0
    sums = _wall_sums(grid)
    return sums[bottom + 1][right + 1] - sums[top][right + 1] - sums[bottom + 1][left] + sums[top][left]


@functools.lru_cache(maxsize=1 << 16)
def line_of_sight(grid: GridMap, a: Cell, b: Cell) -> bool:
    """A line between the cells never leaves their bounding box, so a box without walls is always clear."""
    return walls_in_box(grid, a, b) == 0 or _clear(grid, a, b) or _clear(grid, b, a)


def can_step(grid: GridMap, from_cell: Cell, to_cell: Cell) -> bool:
    if not grid.is_floor(to_cell):
        return False
    delta_x, delta_y = to_cell[0] - from_cell[0], to_cell[1] - from_cell[1]
    if delta_x != 0 and delta_y != 0:
        return (from_cell[0] + delta_x, from_cell[1]) not in grid.walls and (
            from_cell[0],
            from_cell[1] + delta_y,
        ) not in grid.walls
    return True


def find_path(
    grid: GridMap, start: Cell, goal: Cell, step_cost: StepCost, budget_ft: int | None = None
) -> tuple[list[Cell], int, int] | None:
    """Dijkstra minimising (provocations, feet) lexicographically over paths costing at most `budget_ft`.

    Labels are (cell, feet spent), so a cheaper but more provoking route survives when the detour does not fit the
    budget. Labels are popped in (provocations, feet) order, so a label is dominated, and skipped, when its cell was
    already settled with no more feet. Returns (path without start, provocations, feet).
    """
    for cell, provocations, feet, path in _settle(grid, start, step_cost, budget_ft):
        if cell == goal:
            return path(), provocations, feet
    return None


def find_paths(
    grid: GridMap, start: Cell, step_cost: StepCost, budget_ft: int | None = None
) -> dict[Cell, tuple[list[Cell], int, int]]:
    """`find_path` to every reachable cell in one search: the (path, provocations, feet) per cell, start excluded."""
    paths: dict[Cell, tuple[list[Cell], int, int]] = {}
    for cell, provocations, feet, path in _settle(grid, start, step_cost, budget_ft):
        if cell != start and cell not in paths:
            paths[cell] = (path(), provocations, feet)
    return paths


def _settle(
    grid: GridMap, start: Cell, step_cost: StepCost, budget_ft: int | None
) -> Iterator[tuple[Cell, int, int, Callable[[], list[Cell]]]]:
    """Yield each settled label as (cell, provocations, feet, path getter), in (provocations, feet) order."""
    counter = itertools.count()
    least_feet: dict[Cell, int] = {}
    settled: list[tuple[Cell, int]] = []  # (cell, index of the parent label, -1 for start)
    heap: list[tuple[int, int, int, Cell, int]] = [(0, 0, next(counter), start, -1)]
    while heap:
        provocations, feet, _, cell, parent = heapq.heappop(heap)
        if least_feet.get(cell, feet + 1) <= feet:
            continue
        least_feet[cell] = feet
        settled.append((cell, parent))
        label = len(settled) - 1
        yield cell, provocations, feet, functools.partial(_trace, settled, label)
        for offset_x, offset_y in NEIGHBOR_ORDER:
            neighbor = (cell[0] + offset_x, cell[1] + offset_y)
            if not can_step(grid, cell, neighbor):
                continue
            cost = step_cost(cell, neighbor)
            if cost is None:
                continue
            candidate_feet = feet + cost[1]
            if budget_ft is not None and candidate_feet > budget_ft:
                continue
            if least_feet.get(neighbor, candidate_feet + 1) <= candidate_feet:
                continue
            heapq.heappush(heap, (provocations + cost[0], candidate_feet, next(counter), neighbor, label))


def _trace(settled: list[tuple[Cell, int]], label: int) -> list[Cell]:
    path: list[Cell] = []
    while settled[label][1] != -1:
        path.append(settled[label][0])
        label = settled[label][1]
    path.reverse()
    return path


def reachable_cells(grid: GridMap, start: Cell, budget_ft: int, step_cost: StepCost) -> dict[Cell, int]:
    """Minimum feet to each cell within budget, ignoring provocations. Excludes start."""
    best: dict[Cell, int] = {start: 0}
    heap: list[tuple[int, int, Cell]] = [(0, 0, start)]
    counter = itertools.count(1)
    while heap:
        feet, _, cell = heapq.heappop(heap)
        if best[cell] != feet:
            continue
        for offset_x, offset_y in NEIGHBOR_ORDER:
            neighbor = (cell[0] + offset_x, cell[1] + offset_y)
            if not can_step(grid, cell, neighbor):
                continue
            cost = step_cost(cell, neighbor)
            if cost is None:
                continue
            total = feet + cost[1]
            if total <= budget_ft and total < best.get(neighbor, budget_ft + 1):
                best[neighbor] = total
                heapq.heappush(heap, (total, next(counter), neighbor))
    del best[start]
    return best
