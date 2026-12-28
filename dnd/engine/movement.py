"""Movement: step costs, path previews, opportunity-attack triggers and resumable step-by-step walking."""

from collections.abc import Sequence

from pydantic import BaseModel

from dnd.content import Cell
from dnd.engine.choices import IllegalChoice, OpportunityAttackOption, PendingChoice, SimpleOption
from dnd.engine.events import Event, Moved, ReactionOffered
from dnd.engine.geometry import FEET_PER_SQUARE, StepCost, distance_ft, find_path, find_paths, reachable_cells
from dnd.engine.predicates import can_react, condition_ids, is_targetable, occupies_cell
from dnd.engine.profiles import AttackProfile, attack_profiles
from dnd.engine.sightings import update_sightings
from dnd.engine.state import Creature, GameState, MoveInProgress
from dnd.engine.stealth import is_hidden
from dnd.engine.visibility import knows

PRONE_STEP_FT = 2 * FEET_PER_SQUARE


class MovePreview(BaseModel):
    path: list[Cell]
    feet: int
    provokes: list[str]


class _Threat(BaseModel):
    creature: str
    position: Cell
    reach_ft: int


def occupied_cells(state: GameState, ignoring: str) -> set[Cell]:
    return {c.position for c in state.creatures.values() if occupies_cell(c) and c.id != ignoring}


def _known_occupied_cells(state: GameState, mover: Creature) -> set[Cell]:
    """Cells the mover's party knows to be occupied by another living creature."""
    return {
        c.position
        for c in state.creatures.values()
        if occupies_cell(c) and c.id != mover.id and knows(state, mover.party, c)
    }


def first_melee_profile(creature: Creature) -> AttackProfile | None:
    return next((profile for profile in attack_profiles(creature) if profile.kind == "melee"), None)


def _threats(state: GameState, mover: Creature, *, known_only: bool = False) -> list[_Threat]:
    """Creatures that could take an opportunity attack against the mover, in id order.

    With `known_only`, only creatures the mover's party can see count: planning must not reveal hidden enemies.
    """
    if mover.budget.disengaged or is_hidden(mover) or not is_targetable(mover):
        return []
    threats = []
    for creature in sorted(state.creatures.values(), key=lambda c: c.id):
        if creature.party == mover.party or not can_react(state, creature):
            continue
        if known_only and not knows(state, mover.party, creature):
            continue
        profile = first_melee_profile(creature)
        if profile is not None:
            threats.append(_Threat(creature=creature.id, position=creature.position, reach_ft=profile.reach_ft))
    return threats


def _provoked(threats: list[_Threat], from_cell: Cell, to_cell: Cell) -> list[str]:
    """Threats whose reach contains `from_cell` but not `to_cell`."""
    return [
        threat.creature
        for threat in threats
        if distance_ft(from_cell, threat.position) <= threat.reach_ft < distance_ft(to_cell, threat.position)
    ]


def step_feet(state: GameState, actor: Creature) -> int:
    return PRONE_STEP_FT if "prone" in condition_ids(state, actor) else FEET_PER_SQUARE


def _enemy_cells(state: GameState, actor: Creature) -> set[Cell]:
    return {c.position for c in state.creatures.values() if occupies_cell(c) and c.party != actor.party}


def step_cost_for(state: GameState, actor: Creature) -> StepCost:
    """Step cost for planning: enemies the actor's party sees block, allies can be passed, prone costs double.

    Provocations count the opportunity attacks of seen enemies a step would trigger. Hidden enemies are ignored, so
    plans never reveal them; the walk stops when it bumps into one.
    """
    feet = step_feet(state, actor)
    blocked = {
        c.position
        for c in state.creatures.values()
        if c.is_alive and c.party != actor.party and knows(state, actor.party, c)
    }
    threats = _threats(state, actor, known_only=True)

    def step_cost(from_cell: Cell, to_cell: Cell) -> tuple[int, int] | None:
        if to_cell in blocked:
            return None
        return len(_provoked(threats, from_cell, to_cell)), feet

    return step_cost


def reachable_for(state: GameState, actor: Creature) -> dict[Cell, int]:
    """Cells the actor can end a move on with its remaining movement."""
    cells = reachable_cells(state.grid, actor.position, actor.budget.movement_left_ft, step_cost_for(state, actor))
    occupied = _known_occupied_cells(state, actor)
    return {cell: feet for cell, feet in cells.items() if cell not in occupied}


def preview_move(state: GameState, actor_id: str, to: Cell, via: Sequence[Cell] = ()) -> MovePreview:
    actor = state.creatures[actor_id]
    step_cost = step_cost_for(state, actor)
    path: list[Cell] = []
    feet = 0
    position = actor.position
    for waypoint in (*via, to):
        budget_ft = actor.budget.movement_left_ft - feet
        leg = find_path(state.grid, position, waypoint, step_cost, budget_ft)
        if leg is None or not leg[0]:
            msg = f"No path from {position} to {waypoint} within {budget_ft} ft"
            raise IllegalChoice(msg)
        path.extend(leg[0])
        feet += leg[2]
        position = waypoint
    if to in _known_occupied_cells(state, actor):
        msg = f"Cell {to} is occupied"
        raise IllegalChoice(msg)
    return MovePreview(path=path, feet=feet, provokes=_provokers_along(state, actor, path))


def _provokers_along(state: GameState, actor: Creature, path: list[Cell]) -> list[str]:
    return _provokers_through(_threats(state, actor, known_only=True), actor.position, path)


def _provokers_through(threats: list[_Threat], start: Cell, path: list[Cell]) -> list[str]:
    provokes: dict[str, None] = {}
    position = start
    for cell in path:
        provokes.update(dict.fromkeys(_provoked(threats, position, cell)))
        position = cell
    return list(provokes)


def provokers_by_cell(state: GameState, actor: Creature, cells: Sequence[Cell]) -> dict[Cell, list[str]]:
    """Known enemies whose opportunity attack the cheapest path to each cell provokes, as `preview_move` reports.

    Cells whose path provokes nothing are left out.
    """
    threats = _threats(state, actor, known_only=True)
    if not threats:
        return {}
    step_cost = step_cost_for(state, actor)
    paths = find_paths(state.grid, actor.position, step_cost, actor.budget.movement_left_ft)
    provokers: dict[Cell, list[str]] = {}
    for cell in cells:
        if cell not in paths:
            continue
        along = _provokers_through(threats, actor.position, paths[cell][0])
        if along:
            provokers[cell] = along
    return provokers


def walk(state: GameState, actor_id: str, path: list[Cell], events: list[Event]) -> bool:
    """Start walking the path. Return True if it stopped to offer a reaction."""
    state.move_in_progress = MoveInProgress(actor=actor_id, remaining=list(path), cost_per_step=[])
    return continue_move(state, events)


def continue_move(state: GameState, events: list[Event]) -> bool:
    """Walk the move in progress one step at a time, spending feet per step.

    Before a step that provokes, offer the reaction to the next provoker (id order) and return True; the mover stays
    in its cell. When the path is done, clear the move and return False.
    """
    move = state.move_in_progress
    if move is None:
        msg = "No move in progress"
        raise IllegalChoice(msg)
    mover = state.creatures[move.actor]
    _fit_to_budget(state, move, mover)
    segment: list[Cell] = []
    spent = 0
    while move.remaining:
        cell = move.remaining[0]
        waiting = [c for c in _provoked(_threats(state, mover), mover.position, cell) if c not in move.offered]
        if waiting:
            _end_segment(mover, segment, spent, events)
            _offer_reaction(state, move, mover, state.creatures[waiting[0]], events)
            return True
        feet = move.cost_per_step.pop(0)
        move.remaining.pop(0)
        move.offered = []
        mover.position = cell
        update_sightings(state)
        mover.budget.movement_left_ft -= feet
        spent += feet
        segment.append(cell)
    _end_segment(mover, segment, spent, events)
    state.move_in_progress = None
    return False


def _fit_to_budget(state: GameState, move: MoveInProgress, mover: Creature) -> None:
    """Recompute step costs and cut the path to the longest affordable prefix that ends on an unoccupied cell.

    The path also stops before the first cell held by an enemy: a hidden enemy the plan could not see.
    """
    feet = step_feet(state, mover)
    occupied = occupied_cells(state, mover.id)
    enemies = _enemy_cells(state, mover)
    open_steps = next((index for index, cell in enumerate(move.remaining) if cell in enemies), len(move.remaining))
    affordable = min(open_steps, mover.budget.movement_left_ft // feet)
    steps = next((count for count in range(affordable, 0, -1) if move.remaining[count - 1] not in occupied), 0)
    move.remaining = move.remaining[:steps]
    move.cost_per_step = [feet] * steps


def _end_segment(mover: Creature, segment: list[Cell], spent: int, events: list[Event]) -> None:
    if segment:
        events.append(Moved(actor=mover.id, path=segment, feet=spent))


def _offer_reaction(
    state: GameState, move: MoveInProgress, mover: Creature, reactor: Creature, events: list[Event]
) -> None:
    profile = first_melee_profile(reactor)
    if profile is None:  # pragma: no cover - threats only include creatures with a melee profile
        msg = f"{reactor.id} has no melee attack"
        raise IllegalChoice(msg)
    move.offered.append(reactor.id)
    events.append(ReactionOffered(actor=reactor.id, trigger="opportunity_attack", against=mover.id))
    state.pending = PendingChoice(
        actor=reactor.id,
        kind="reaction",
        options=[
            OpportunityAttackOption(
                label=f"Opportunity attack with {profile.name} against {mover.name}",
                attack=profile.id,
                target=mover.id,
            ),
            SimpleOption(type="decline", label="Decline", cost="free"),
        ],
    )
