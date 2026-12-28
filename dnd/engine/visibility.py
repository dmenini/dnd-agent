"""Shared fog of war: what a party can see by line of sight from its conscious members."""

from dnd.content import Cell
from dnd.engine.geometry import line_of_sight
from dnd.engine.predicates import is_present
from dnd.engine.state import Creature, GameState
from dnd.engine.stealth import is_hidden


def sees(state: GameState, party: str, cell: Cell) -> bool:
    """True if a conscious member of the party has line of sight to the cell."""
    return any(
        line_of_sight(state.grid, member.position, cell)
        for member in state.creatures.values()
        if member.party == party and member.is_conscious and (member.summon is None or member.summon.sees)
    )


def knows(state: GameState, party: str, creature: Creature) -> bool:
    """True if the party knows where the creature is: its own members always, others when seen and not hidden."""
    if not is_present(creature):
        return False
    return creature.party == party or (sees(state, party, creature.position) and not is_hidden(creature))
