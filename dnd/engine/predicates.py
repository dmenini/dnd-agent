"""Evaluation of rule predicates against a query's actor and target."""

from dataclasses import dataclass

from dnd.content import RollMode, SpellDef, WeaponDef
from dnd.content.schema.predicates import (
    ActorTurn,
    AllOf,
    AllyAdjacentToTarget,
    AnyOf,
    AttackAvailable,
    AttackHit,
    AttackIsFinesseOrRanged,
    AttackIsMelee,
    AttackIsRanged,
    AttackIsWeapon,
    AttackRollMode,
    AttackUsesAbility,
    FirstAttackOfTurn,
    Marked,
    Not,
    Predicate,
    SelfHasCondition,
    SelfIncapacitated,
    SourceVisible,
    SpellIsArea,
    SpellMinLevel,
    SpellSchoolIs,
    TargetHasCondition,
    TargetWearsMetalArmor,
    TargetWithin,
    WearingArmor,
    WieldingOneHandedMeleeOnly,
    WieldingShield,
)
from dnd.content.schema.spells import AreaTarget
from dnd.engine.geometry import distance_ft, line_of_sight
from dnd.engine.profiles import AttackProfile
from dnd.engine.state import Creature, GameState

ADJACENT_FT = 5


@dataclass(frozen=True)
class RollOutcome:
    """How an attack roll turned out: the mode the d20 was rolled in, and whether it hit or crit."""

    mode: RollMode
    hit: bool
    crit: bool


def is_present(creature: Creature) -> bool:
    """False once a summon has vanished: it stays in the state for its ids but is out of play."""
    return not creature.gone


def commanded_summons(state: GameState, owner: Creature) -> list[Creature]:
    """The owner's present, conscious commanded summons, in creature order."""
    return [
        creature
        for creature in state.creatures.values()
        if creature.summon is not None
        and creature.summon.control == "commanded"
        and creature.summon.owner == owner.id
        and is_present(creature)
        and creature.is_conscious
    ]


def provides_vision(creature: Creature) -> bool:
    """Whether the creature adds to its party's sight: conscious, and not a summon that does not see."""
    return creature.is_conscious and (creature.summon is None or creature.summon.sees)


def is_targetable(creature: Creature) -> bool:
    """Whether an attack, spell or area can pick the creature: present, and not a summon that cannot be targeted."""
    return is_present(creature) and (creature.summon is None or creature.summon.targetable)


def occupies_cell(creature: Creature) -> bool:
    """Whether the creature takes up its cell: alive (a vanished summon is dead) and not a non-blocking summon."""
    return creature.is_alive and (creature.summon is None or creature.summon.blocks)


def has_bonus_attack(state: GameState, actor: Creature) -> bool:
    """True on the actor's own turn with a bonus action left and a `bonus_attack` condition (Frenzy)."""
    return (
        actor.budget.bonus_actions >= 1
        and state.current_actor.id == actor.id
        and any(
            state.conditions[condition].bonus_attack == "melee_weapon"
            for condition in condition_ids(state, actor)
            if condition in state.conditions
        )
    )


def condition_ids(state: GameState, creature: Creature) -> list[str]:
    """Active condition ids plus those they also apply, recursively, deduplicated in first-seen order."""
    found: dict[str, None] = {}

    def visit(condition_id: str) -> None:
        if condition_id in found:
            return
        found[condition_id] = None
        definition = state.conditions.get(condition_id)
        if definition is not None:
            for extra in definition.also_apply:
                visit(extra)

    for active in creature.conditions:
        visit(active.condition)
    return list(found)


def is_incapacitated(state: GameState, creature: Creature) -> bool:
    if not creature.is_conscious:
        return True
    return any(
        state.conditions[condition_id].incapacitated
        for condition_id in condition_ids(state, creature)
        if condition_id in state.conditions
    )


def can_react(state: GameState, creature: Creature) -> bool:
    """Whether the creature has its reaction, is not incapacitated and bears no condition that blocks reactions.

    A commanded summon never reacts: it has no turn and no controller, and acts only when its owner commands it.
    """
    if creature.summon is not None and creature.summon.control == "commanded":
        return False
    return (
        creature.budget.reaction_available
        and not is_incapacitated(state, creature)
        and not any(
            state.conditions[condition_id].no_reactions
            for condition_id in condition_ids(state, creature)
            if condition_id in state.conditions
        )
    )


def _is_one_handed_melee(actor: Creature, weapon: WeaponDef) -> bool:
    if weapon.kind != "melee" or "two_handed" in weapon.properties:
        return False
    two_handed_grip = weapon.versatile_damage is not None and actor.shield is None
    return not two_handed_grip


def evaluate_predicate(  # noqa: C901, PLR0911, PLR0912
    state: GameState,
    predicate: Predicate,
    actor: Creature,
    target: Creature | None,
    attack: AttackProfile | None,
    spell: SpellDef | None = None,
    source: Creature | None = None,
    *,
    outcome: RollOutcome | None = None,
) -> bool:
    def check(inner: Predicate) -> bool:
        return evaluate_predicate(state, inner, actor, target, attack, spell, source, outcome=outcome)

    match predicate:
        case WearingArmor():
            return actor.armor is not None
        case WieldingShield():
            return actor.shield is not None
        case AttackIsMelee():
            return attack is not None and attack.kind == "melee"
        case AttackIsRanged():
            return attack is not None and attack.kind == "ranged"
        case AttackIsWeapon():
            return attack is not None and attack.source == "weapon"
        case AttackHit():
            return outcome is not None and outcome.hit
        case AttackRollMode(mode=mode):
            return outcome is not None and outcome.mode == mode
        case AttackIsFinesseOrRanged():
            return attack is not None and (
                attack.kind == "ranged" or (attack.weapon is not None and "finesse" in attack.weapon.properties)
            )
        case TargetWearsMetalArmor():
            return target is not None and target.armor is not None and target.armor.metal
        case SpellSchoolIs(school=school):
            return spell is not None and spell.school == school
        case SpellIsArea():
            return spell is not None and isinstance(spell.target, AreaTarget)
        case SpellMinLevel(level=level):
            return spell is not None and spell.level >= level
        case WieldingOneHandedMeleeOnly():
            return len(actor.weapons) == 1 and _is_one_handed_melee(actor, actor.weapons[0])
        case SelfHasCondition(condition=condition):
            return condition in condition_ids(state, actor)
        case TargetHasCondition(condition=condition):
            return target is not None and condition in condition_ids(state, target)
        case AllyAdjacentToTarget():
            return target is not None and any(
                ally.id not in (actor.id, target.id)
                and ally.party == actor.party
                and is_targetable(ally)
                and not is_incapacitated(state, ally)
                and distance_ft(ally.position, target.position) <= ADJACENT_FT
                for ally in state.creatures.values()
            )
        case TargetWithin(feet=feet):
            return target is not None and distance_ft(actor.position, target.position) <= feet
        case Marked(mark=mark):
            return mark in actor.marks
        case AttackUsesAbility(ability=ability):
            return attack is not None and attack.ability == ability
        case ActorTurn():
            return state.current_actor.id == actor.id
        case FirstAttackOfTurn():
            return actor.budget.attacks_made == 0
        case AttackAvailable():
            return actor.budget.actions >= 1 or has_bonus_attack(state, actor)
        case SourceVisible():
            return (
                source is not None and actor.is_conscious and line_of_sight(state.grid, actor.position, source.position)
            )
        case SelfIncapacitated():
            return is_incapacitated(state, actor)
        case AllOf(of=parts):
            return all(check(part) for part in parts)
        case AnyOf(of=parts):
            return any(check(part) for part in parts)
        case Not(of=inner):
            return not check(inner)
    return False
