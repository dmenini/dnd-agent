"""Grid geometry: distances, line of sight and pathfinding on a 5 ft square grid."""

import heapq
import itertools
from typing import Protocol, Self

from pydantic import BaseModel

from dnd.content.schema.common import Cell

FEET_PER_SQUARE = 5

# N, NE, E, SE, S, SW, W, NW
NEIGHBOR_ORDER = ((0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1))


class GridMap(BaseModel):
    width: int
    height: int
    walls: set[Cell]

    @classmethod
    def from_rows(cls, rows: list[str]) -> Self:
        walls = {(x, y) for y, row in enumerate(rows) for x, char in enumerate(row) if char == "#"}
        return cls(width=max((len(row) for row in rows), default=0), height=len(rows), walls=walls)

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


def line_of_sight(grid: GridMap, a: Cell, b: Cell) -> bool:
    return _clear(grid, a, b) or _clear(grid, b, a)


def _can_step(grid: GridMap, from_cell: Cell, to_cell: Cell) -> bool:
    if not grid.is_floor(to_cell):
        return False
    delta_x, delta_y = to_cell[0] - from_cell[0], to_cell[1] - from_cell[1]
    if delta_x != 0 and delta_y != 0:
        return (from_cell[0] + delta_x, from_cell[1]) not in grid.walls and (
            from_cell[0],
            from_cell[1] + delta_y,
        ) not in grid.walls
    return True


def find_path(grid: GridMap, start: Cell, goal: Cell, step_cost: StepCost) -> tuple[list[Cell], int, int] | None:
    """Dijkstra minimising (provocations, feet) lexicographically. Returns (path without start, provocations, feet)."""
    counter = itertools.count()
    best: dict[Cell, tuple[int, int]] = {start: (0, 0)}
    previous: dict[Cell, Cell] = {}
    heap: list[tuple[int, int, int, Cell]] = [(0, 0, next(counter), start)]
    while heap:
        provocations, feet, _, cell = heapq.heappop(heap)
        if best.get(cell) != (provocations, feet):
            continue
        if cell == goal:
            path: list[Cell] = []
            while cell != start:
                path.append(cell)
                cell = previous[cell]
            path.reverse()
            return path, provocations, feet
        for offset_x, offset_y in NEIGHBOR_ORDER:
            neighbor = (cell[0] + offset_x, cell[1] + offset_y)
            if not _can_step(grid, cell, neighbor):
                continue
            cost = step_cost(cell, neighbor)
            if cost is None:
                continue
            candidate = (provocations + cost[0], feet + cost[1])
            if neighbor not in best or candidate < best[neighbor]:
                best[neighbor] = candidate
                previous[neighbor] = cell
                heapq.heappush(heap, (candidate[0], candidate[1], next(counter), neighbor))
    return None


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
            if not _can_step(grid, cell, neighbor):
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
