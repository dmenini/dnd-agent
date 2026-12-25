"""Shared fog of war: what a party can see by line of sight from its conscious members."""

from dnd.content import Cell
from dnd.engine.geometry import line_of_sight
from dnd.engine.state import Creature, GameState


def sees(state: GameState, party: str, cell: Cell) -> bool:
    """True if a conscious member of the party has line of sight to the cell."""
    return any(
        line_of_sight(state.grid, member.position, cell)
        for member in state.creatures.values()
        if member.party == party and member.is_conscious
    )


def knows(state: GameState, party: str, creature: Creature) -> bool:
    """True if the party knows where the creature is: its own members always, others when seen."""
    return creature.party == party or sees(state, party, creature.position)
