"""Per-party memory of where enemies were last seen, and the last round with any contact. Summons count for neither."""

from dnd.engine.geometry import distance_ft
from dnd.engine.predicates import ADJACENT_FT, provides_vision
from dnd.engine.state import Creature, GameState, Sighting
from dnd.engine.visibility import knows


def update_sightings(state: GameState) -> None:
    """Record what each party knows now. Idempotent; call it after every step and choice."""
    for party in state.parties:
        current = {sighting.creature: sighting for sighting in state.sightings.get(party, [])}
        members = [c for c in state.creatures.values() if c.party == party and provides_vision(c)]
        for enemy in state.creatures.values():
            if enemy.party == party or enemy.summon is not None:  # a summon is neither contact nor hunted
                continue
            if knows(state, party, enemy):
                if enemy.dead:
                    current.pop(enemy.id, None)
                    continue
                current[enemy.id] = Sighting(creature=enemy.id, cell=enemy.position, round=state.round)
                if enemy.is_conscious:  # a downed enemy is no threat, so it does not keep contact open
                    state.last_contact_round = state.round
            elif enemy.id in current and _searched(members, current[enemy.id]):
                del current[enemy.id]
        state.sightings[party] = [current[creature_id] for creature_id in sorted(current)]


def _searched(members: list[Creature], sighting: Sighting) -> bool:
    """A conscious member stands on or next to the sighting cell, so the party knows the enemy is gone."""
    return any(distance_ft(member.position, sighting.cell) <= ADJACENT_FT for member in members)
