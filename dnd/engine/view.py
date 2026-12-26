"""What a party can see: shared fog of war and hidden enemy stats."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

from dnd.content import Ability, ActionDef, Cell
from dnd.engine.choices import PendingChoice
from dnd.engine.predicates import condition_ids
from dnd.engine.profiles import AttackProfile, attack_profiles
from dnd.engine.state import Creature, DeathSaves, GameState, Outcome, Sighting
from dnd.engine.stats import armor_class, speed_ft
from dnd.engine.visibility import sees

HealthState = Literal["unhurt", "hurt", "bloodied", "near_death", "down"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreatureDetails(_Model):
    hp: int
    max_hp: int
    ac: int
    abilities: dict[Ability, int]
    speed_ft: int
    resources: dict[str, int]
    items: dict[str, int]
    death_saves: DeathSaves
    attacks: list[AttackProfile]
    actions: list[ActionDef]


class CreatureView(_Model):
    id: str
    name: str
    party: str
    kind: Literal["character", "monster"]
    position: Cell
    conditions: list[str]
    health: HealthState
    dead: bool
    details: CreatureDetails | None


class PartyView(_Model):
    party: str
    round: int
    active_actor: str | None
    width: int
    height: int
    walls: list[Cell]
    visible_cells: list[Cell]
    creatures: list[CreatureView]
    pending: PendingChoice | None
    outcome: Outcome | None
    last_seen: list[Sighting]  # the party's sightings of enemies it does not see now


def health_state(hp: int, max_hp: int, *, dead: bool) -> HealthState:
    if dead or hp <= 0:
        return "down"
    if hp >= max_hp:
        return "unhurt"
    if hp * 4 <= max_hp:
        return "near_death"
    if hp * 2 <= max_hp:
        return "bloodied"
    return "hurt"


def _row_major(cell: Cell) -> tuple[int, int]:
    return cell[1], cell[0]


def _details(scratch: GameState, creature_id: str) -> CreatureDetails:
    creature = scratch.creatures[creature_id]
    return CreatureDetails(
        hp=creature.hp,
        max_hp=creature.max_hp,
        ac=armor_class(scratch, creature)[0],
        abilities=dict(creature.abilities),
        speed_ft=speed_ft(scratch, creature),
        resources=dict(creature.resources),
        items=dict(creature.items),
        death_saves=creature.death_saves.model_copy(),
        attacks=attack_profiles(creature),
        actions=list(creature.actions),
    )


def _creature_view(scratch: GameState, creature: Creature, *, with_details: bool) -> CreatureView:
    return CreatureView(
        id=creature.id,
        name=creature.name,
        party=creature.party,
        kind=creature.kind,
        position=creature.position,
        conditions=condition_ids(scratch, creature),
        health=health_state(creature.hp, creature.max_hp, dead=creature.dead),
        dead=creature.dead,
        details=_details(scratch, creature.id) if with_details else None,
    )


def party_view(state: GameState, party: str, *, debug: bool = False) -> PartyView:
    """Build the view for one party. The state is never mutated: derived stats run on a deep copy."""
    scratch = state.model_copy(deep=True)
    grid = scratch.grid
    floor = [(x, y) for y in range(grid.height) for x in range(grid.width) if grid.is_floor((x, y))]
    visible = floor if debug else [cell for cell in floor if sees(scratch, party, cell)]
    visible_set = set(visible)

    creatures = [
        _creature_view(scratch, creature, with_details=debug or creature.party == party)
        for creature in scratch.creatures.values()
        if debug or creature.party == party or creature.position in visible_set
    ]
    pending = scratch.pending
    actor = scratch.creatures[pending.actor] if pending is not None else None
    actor_known = actor is not None and (debug or actor.party == party or actor.position in visible_set)
    own_pending = pending if pending is not None and scratch.creatures[pending.actor].party == party else None
    return PartyView(
        party=party,
        round=scratch.round,
        active_actor=actor.id if actor is not None and actor_known else None,
        width=grid.width,
        height=grid.height,
        walls=sorted(grid.walls, key=_row_major),
        visible_cells=sorted(visible, key=_row_major),
        creatures=creatures,
        pending=own_pending,
        outcome=scratch.outcome,
        last_seen=[
            sighting
            for sighting in scratch.sightings.get(party, [])
            if sighting.creature not in {creature.id for creature in creatures}
        ],
    )
