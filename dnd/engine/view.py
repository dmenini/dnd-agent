"""What a party can see: shared fog of war and hidden enemy stats."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

from dnd.content import Ability, ActionDef, Cell, CreatureType, SummonControl
from dnd.engine.choices import PendingChoice
from dnd.engine.predicates import condition_ids, is_present
from dnd.engine.profiles import AttackProfile, attack_profiles
from dnd.engine.state import (
    ActiveCondition,
    Concentration,
    ConditionEndPoint,
    Creature,
    DeathSaves,
    GameState,
    Outcome,
    TurnBudget,
)
from dnd.engine.stats import armor_class, speed_ft
from dnd.engine.visibility import knows, sees

HealthState = Literal["unhurt", "hurt", "bloodied", "near_death", "down"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConditionEnd(_Model):
    condition: str
    end: ConditionEndPoint | None
    concentration: bool


class CreatureDetails(_Model):
    hp: int
    max_hp: int
    ac: int
    abilities: dict[Ability, int]
    speed_ft: int
    resources: dict[str, int]
    resources_max: dict[str, int]
    items: dict[str, int]
    death_saves: DeathSaves
    attacks: list[AttackProfile]
    attacks_per_action: int
    actions: list[ActionDef]
    budget: TurnBudget
    condition_ends: list[ConditionEnd]
    concentration: Concentration | None


class CreatureView(_Model):
    id: str
    name: str
    party: str
    kind: Literal["character", "monster"]
    creature_type: CreatureType
    position: Cell
    conditions: list[str]
    health: HealthState
    dead: bool
    summon_owner: str | None
    control: SummonControl | None
    details: CreatureDetails | None


class SightingView(_Model):
    creature: str
    name: str
    cell: Cell
    round: int


class PartyView(_Model):
    party: str
    round: int
    turn_order: list[str]  # initiative order, only creatures in `creatures`
    debug: bool
    active_actor: str | None
    width: int
    height: int
    walls: list[Cell]
    concealed: list[Cell]  # concealed floor (`,`): terrain like walls, so the whole map, not only what is in sight
    visible_cells: list[Cell]
    party_visible_cells: list[Cell] | None  # what the party itself sees; only set in the debug view
    creatures: list[CreatureView]
    pending: PendingChoice | None
    outcome: Outcome | None
    last_seen: list[SightingView]  # the party's sightings of enemies it does not see now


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


def _condition_end(state: GameState, active: ActiveCondition, party: str, *, debug: bool) -> ConditionEnd:
    """The end of an instance. What an enemy caster applied shows no caster, end or concentration."""
    if not debug and active.caster is not None and state.creatures[active.caster].party != party:
        return ConditionEnd(condition=active.condition, end=None, concentration=False)
    return ConditionEnd(
        condition=active.condition,
        end=active.end,
        concentration=active.concentration,
    )


def _details(state: GameState, creature_id: str, party: str, *, debug: bool) -> CreatureDetails:
    creature = state.creatures[creature_id]
    return CreatureDetails(
        hp=creature.hp,
        max_hp=creature.max_hp,
        ac=armor_class(state, creature)[0],
        abilities=dict(creature.abilities),
        speed_ft=speed_ft(state, creature),
        resources=dict(creature.resources),
        resources_max=dict(creature.max_resources),
        items=dict(creature.items),
        death_saves=creature.death_saves.model_copy(),
        attacks=attack_profiles(creature),
        attacks_per_action=creature.attacks_per_action,
        actions=list(creature.actions),
        budget=creature.budget.model_copy(),
        condition_ends=[_condition_end(state, active, party, debug=debug) for active in creature.conditions],
        concentration=creature.concentration,
    )


def _summon_owner(state: GameState, creature: Creature, party: str, *, reveal: bool) -> str | None:
    """The owner of a summon, only if the party knows where the owner is (or the view reveals all)."""
    if creature.summon is None:
        return None
    owner = state.creatures[creature.summon.owner]
    return owner.id if reveal or knows(state, party, owner) else None


def _creature_view(
    state: GameState, creature: Creature, party: str, *, debug: bool, with_details: bool, reveal: bool
) -> CreatureView:
    return CreatureView(
        id=creature.id,
        name=creature.name,
        party=creature.party,
        kind=creature.kind,
        creature_type=creature.creature_type,
        position=creature.position,
        conditions=condition_ids(state, creature),
        health=health_state(creature.hp, creature.max_hp, dead=creature.dead),
        dead=creature.dead,
        summon_owner=_summon_owner(state, creature, party, reveal=reveal),
        control=creature.summon.control if creature.summon is not None else None,
        details=_details(state, creature.id, party, debug=debug) if with_details else None,
    )


def party_view(state: GameState, party: str, *, debug: bool = False) -> PartyView:
    """Build the view for one party. The state is never mutated: derived stats roll no dice."""
    grid = state.grid
    floor = [(x, y) for y in range(grid.height) for x in range(grid.width) if grid.is_floor((x, y))]
    # A won or lost fight ends the fog: nobody conscious may be left to see, yet the board should stay readable.
    # A fight that breaks off has no winner and keeps the fog.
    over = state.outcome is not None and state.outcome.winner is not None
    visible = floor if debug or over else [cell for cell in floor if sees(state, party, cell)]

    creatures = [
        _creature_view(
            state, creature, party, debug=debug, with_details=debug or creature.party == party, reveal=debug or over
        )
        for creature in state.creatures.values()
        if is_present(creature) and (debug or over or knows(state, party, creature))
    ]
    pending = state.pending
    actor = state.creatures[pending.actor] if pending is not None else None
    actor_known = actor is not None and (debug or over or knows(state, party, actor))
    own_pending = (
        pending.model_copy(deep=True) if pending is not None and state.creatures[pending.actor].party == party else None
    )
    shown_ids = {creature.id for creature in creatures}
    return PartyView(
        party=party,
        round=state.round,
        turn_order=[creature_id for creature_id in state.turn_order if creature_id in shown_ids],
        debug=debug,
        active_actor=actor.id if actor is not None and actor_known else None,
        width=grid.width,
        height=grid.height,
        walls=sorted(grid.walls, key=_row_major),
        concealed=sorted(grid.concealed, key=_row_major),
        visible_cells=sorted(visible, key=_row_major),
        party_visible_cells=(
            sorted((cell for cell in floor if sees(state, party, cell)), key=_row_major) if debug else None
        ),
        creatures=creatures,
        pending=own_pending,
        outcome=state.outcome,
        last_seen=[
            SightingView(
                creature=sighting.creature,
                name=state.creatures[sighting.creature].name,
                cell=sighting.cell,
                round=sighting.round,
            )
            for sighting in state.sightings.get(party, [])
            if sighting.creature not in shown_ids and is_present(state.creatures[sighting.creature])
        ],
    )
