"""Movement: step costs, path previews and step-by-step walking."""

from collections.abc import Sequence

from pydantic import BaseModel

from dnd.content import Cell
from dnd.engine.choices import IllegalChoice
from dnd.engine.events import Event, Moved
from dnd.engine.geometry import FEET_PER_SQUARE, StepCost, find_path, reachable_cells
from dnd.engine.predicates import condition_ids
from dnd.engine.state import Creature, GameState

PRONE_STEP_FT = 2 * FEET_PER_SQUARE


class MovePreview(BaseModel):
    path: list[Cell]
    feet: int
    provokes: list[str]


def occupied_cells(state: GameState, ignoring: str) -> set[Cell]:
    return {c.position for c in state.creatures.values() if c.is_alive and c.id != ignoring}


def step_cost_for(state: GameState, actor: Creature) -> StepCost:
    """Step cost for the actor: enemies block, allies can be passed, prone movement costs double."""
    feet = PRONE_STEP_FT if "prone" in condition_ids(state, actor) else FEET_PER_SQUARE
    blocked = {c.position for c in state.creatures.values() if c.is_alive and c.party != actor.party}

    def step_cost(from_cell: Cell, to_cell: Cell) -> tuple[int, int] | None:  # noqa: ARG001
        if to_cell in blocked:
            return None
        return 0, feet

    return step_cost


def reachable_for(state: GameState, actor: Creature) -> dict[Cell, int]:
    """Cells the actor can end a move on with its remaining movement."""
    cells = reachable_cells(state.grid, actor.position, actor.budget.movement_left_ft, step_cost_for(state, actor))
    occupied = occupied_cells(state, actor.id)
    return {cell: feet for cell, feet in cells.items() if cell not in occupied}


def preview_move(state: GameState, actor_id: str, to: Cell, via: Sequence[Cell] = ()) -> MovePreview:
    actor = state.creatures[actor_id]
    step_cost = step_cost_for(state, actor)
    path: list[Cell] = []
    feet = 0
    position = actor.position
    for waypoint in (*via, to):
        leg = find_path(state.grid, position, waypoint, step_cost)
        if leg is None or not leg[0]:
            msg = f"No path from {position} to {waypoint}"
            raise IllegalChoice(msg)
        path.extend(leg[0])
        feet += leg[2]
        position = waypoint
    if feet > actor.budget.movement_left_ft:
        msg = f"Move costs {feet} ft but only {actor.budget.movement_left_ft} ft left"
        raise IllegalChoice(msg)
    if to in occupied_cells(state, actor_id):
        msg = f"Cell {to} is occupied"
        raise IllegalChoice(msg)
    return MovePreview(path=path, feet=feet, provokes=[])


def walk(state: GameState, actor_id: str, path: list[Cell], events: list[Event]) -> None:
    """Move the actor one cell at a time, spending feet per step."""
    actor = state.creatures[actor_id]
    step_cost = step_cost_for(state, actor)
    spent = 0
    for cell in path:
        cost = step_cost(actor.position, cell)
        if cost is None:  # pragma: no cover - preview_move already validated the path
            msg = f"Cannot step to {cell}"
            raise IllegalChoice(msg)
        actor.budget.movement_left_ft -= cost[1]
        spent += cost[1]
        actor.position = cell
    events.append(Moved(actor=actor_id, path=path, feet=spent))
