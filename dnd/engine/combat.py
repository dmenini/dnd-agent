"""Attacks, saving throws, damage and effects."""

from collections.abc import Collection
from typing import Literal

from dnd.content import Ability, Cell, DamageType, Effect, SpellDef
from dnd.content.schema.effects import (
    ApplyConditionEffect,
    DamageEffect,
    GrantActionEffect,
    HealEffect,
    PushEffect,
    SaveEffect,
    TeleportEffect,
)
from dnd.engine.abilities import ability_mod, variables_for
from dnd.engine.durations import instance_for
from dnd.engine.events import (
    AttackRolled,
    ConditionAdded,
    ConditionRemoved,
    Contribution,
    CreatureDowned,
    DamageDealt,
    Event,
    Healed,
    Pushed,
    SavingThrowRolled,
    Teleported,
)
from dnd.engine.expressions import Evaluated, evaluate
from dnd.engine.geometry import FEET_PER_SQUARE, can_step, distance_ft
from dnd.engine.modifiers import Query, query, roll_mode
from dnd.engine.predicates import ADJACENT_FT, condition_ids, is_incapacitated
from dnd.engine.profiles import AttackProfile
from dnd.engine.state import ActiveCondition, Creature, DeathSaves, GameState
from dnd.engine.stats import armor_class, crit_threshold

Adjustment = Literal["none", "resisted", "vulnerable", "immune"]

_NATURAL_MISS = 1
_NATURAL_HIT = 20
DEATH_SAVES_NEEDED = 3


def ranged_penalties(
    state: GameState,
    attacker: Creature,
    target: Creature,
    profile: AttackProfile,
    hostile_ids: Collection[str] | None = None,
) -> list[str]:
    """Disadvantage sources of a ranged attack. With `hostile_ids`, only those hostiles count as adjacent."""
    if profile.kind != "ranged":
        return []
    sources = []
    if (
        profile.normal_range_ft is not None
        and distance_ft(attacker.position, target.position) > profile.normal_range_ft
    ):
        sources.append("long_range")
    if any(
        other.party != attacker.party
        and (hostile_ids is None or other.id in hostile_ids)
        and not is_incapacitated(state, other)
        and distance_ft(attacker.position, other.position) <= ADJACENT_FT
        for other in state.creatures.values()
    ):
        sources.append("hostile_adjacent")
    return sources


def _adjust(target: Creature, damage_type: DamageType, amount: int) -> tuple[int, Adjustment]:
    if damage_type in target.immunities:
        return 0, "immune"
    if damage_type in target.resistances:
        return amount // 2, "resisted"
    if damage_type in target.vulnerabilities:
        return amount * 2, "vulnerable"
    return amount, "none"


def resolve_attack(
    state: GameState,
    attacker: Creature,
    target: Creature,
    profile: AttackProfile,
    events: list[Event],
    *,
    spell: SpellDef | None = None,
    spell_level: int = 0,
) -> None:
    result = query(
        state,
        Query(
            kind="attack_roll",
            actor=attacker.id,
            target=target.id,
            attack=profile,
            spell=spell,
            spell_level=spell_level,
        ),
    )
    penalties = [
        Contribution(source=source, kind="disadvantage")
        for source in ranged_penalties(state, attacker, target, profile)
    ]
    rule_contributions = [*result.contributions, *penalties]
    d20 = state.dice.d20(roll_mode(rule_contributions))
    target_ac, _ = armor_class(state, target)
    total = d20.kept + profile.to_hit + result.add
    threshold_crit = d20.kept >= crit_threshold(state, attacker)
    if d20.kept == _NATURAL_MISS:
        hit = False
    elif d20.kept == _NATURAL_HIT or threshold_crit:
        hit = True
    else:
        hit = total >= target_ac
    crit = hit and (threshold_crit or result.auto_crit)
    events.append(
        AttackRolled(
            actor=attacker.id,
            target=target.id,
            attack=profile.id,
            d20=d20,
            contributions=[*profile.to_hit_parts, *rule_contributions],
            total=total,
            target_ac=target_ac,
            hit=hit,
            crit=crit,
        )
    )
    if not hit:
        return
    rolled = evaluate(profile.damage, variables_for(attacker, spell_level=spell_level), state.dice, crit=crit)
    bonus = query(
        state,
        Query(
            kind="damage_roll",
            actor=attacker.id,
            target=target.id,
            attack=profile,
            spell=spell,
            spell_level=spell_level,
        ),
    )
    raw_amount = max(0, rolled.total + bonus.add)
    amount, adjustment = _adjust(target, profile.damage_type, raw_amount)
    events.append(
        DamageDealt(
            target=target.id,
            source=attacker.id,
            amount=amount,
            raw_amount=raw_amount,
            damage_type=profile.damage_type,
            dice=rolled.dice,
            contributions=[*profile.damage_parts, *bonus.contributions],
            adjustment=adjustment,
        )
    )
    take_damage(target, amount, crit, events)
    if target.is_alive:
        apply_effects(state, attacker, target, profile.on_hit, profile.id, events)


def deal_damage(
    state: GameState,
    source: Creature,
    target: Creature,
    amount: int | str,
    damage_type: DamageType,
    events: list[Event],
    *,
    spell_level: int = 0,
) -> None:
    """Roll damage with the source's variables, apply resistance, immunity or vulnerability, and take it."""
    rolled = roll_damage(state, source, amount, spell_level=spell_level)
    apply_damage(source, target, rolled.total, rolled.dice, damage_type, events)


def roll_damage(state: GameState, source: Creature, amount: int | str, *, spell_level: int = 0) -> Evaluated:
    """Roll a damage expression with the source's variables. An area spell rolls once for all its targets."""
    return evaluate(amount, variables_for(source, spell_level=spell_level), state.dice)


def apply_damage(
    source: Creature, target: Creature, total: int, dice: list[int], damage_type: DamageType, events: list[Event]
) -> None:
    """Apply resistance, immunity or vulnerability to rolled damage, report it and take it."""
    raw_amount = max(0, total)
    adjusted, adjustment = _adjust(target, damage_type, raw_amount)
    events.append(
        DamageDealt(
            target=target.id,
            source=source.id,
            amount=adjusted,
            raw_amount=raw_amount,
            damage_type=damage_type,
            dice=dice,
            contributions=[],
            adjustment=adjustment,
        )
    )
    take_damage(target, adjusted, False, events)  # noqa: FBT003


def take_damage(target: Creature, amount: int, crit: bool, events: list[Event]) -> None:  # noqa: FBT001
    """Reduce hit points and apply the 0-HP rules: monsters die, characters fall unconscious or die."""
    if target.dead or amount <= 0:
        return
    if target.hp == 0:
        _damage_while_down(target, amount, crit, events)
        return
    previous_hp = target.hp
    target.hp = max(0, target.hp - amount)
    if target.hp > 0:
        return
    if target.kind == "monster" or amount - previous_hp >= target.max_hp:
        target.dead = True
    else:
        _add_dying_condition(target, "unconscious", events)
        _add_dying_condition(target, "prone", events)
        target.death_saves = DeathSaves()
    events.append(CreatureDowned(target=target.id, dead=target.dead))


def _damage_while_down(target: Creature, amount: int, crit: bool, events: list[Event]) -> None:  # noqa: FBT001
    """Damage at 0 HP: massive damage kills; otherwise add failures, restarting the saves of a stable creature."""
    if target.death_saves.stable:
        target.death_saves = DeathSaves()
    saves = target.death_saves
    saves.failures = min(DEATH_SAVES_NEEDED, saves.failures + (2 if crit else 1))
    if amount >= target.max_hp or saves.failures >= DEATH_SAVES_NEEDED:
        target.dead = True
        events.append(CreatureDowned(target=target.id, dead=True))


def _add_dying_condition(target: Creature, condition: str, events: list[Event]) -> None:
    if any(active.condition == condition for active in target.conditions):
        return
    target.conditions.append(ActiveCondition(condition=condition, source="dying"))
    events.append(ConditionAdded(target=target.id, condition=condition))


def heal(
    target: Creature,
    amount: int,
    events: list[Event],
    *,
    source: str,
    dice: list[int] | None = None,
) -> None:
    """Restore hit points up to the maximum. Healing from 0 removes unconscious (prone stays). Dead: no effect."""
    if target.dead:
        return
    was_down = target.hp == 0
    previous_hp = target.hp
    target.hp = min(target.max_hp, target.hp + amount)
    events.append(
        Healed(target=target.id, source=source, amount=target.hp - previous_hp, rolled=amount, dice=dice or [])
    )
    if was_down and target.hp > 0:
        target.death_saves = DeathSaves()
        remove_unconscious(target, events)


def remove_unconscious(target: Creature, events: list[Event]) -> None:
    if not any(active.condition == "unconscious" for active in target.conditions):
        return
    target.conditions = [active for active in target.conditions if active.condition != "unconscious"]
    events.append(ConditionRemoved(target=target.id, condition="unconscious"))


def saving_throw(state: GameState, creature: Creature, ability: Ability, dc: int, events: list[Event]) -> bool:
    parts = [Contribution(source=f"{ability}_mod", kind="add", value=ability_mod(creature.abilities[ability]))]
    if ability in creature.saves:
        parts.append(Contribution(source="proficiency", kind="add", value=creature.proficiency_bonus))
    result = query(state, Query(kind="saving_throw", actor=creature.id, ability=ability))
    d20 = state.dice.d20(result.mode)
    total = d20.kept + sum(part.value or 0 for part in parts) + result.add
    success = not result.auto_fail and total >= dc
    events.append(
        SavingThrowRolled(
            actor=creature.id,
            ability=ability,
            dc=dc,
            d20=d20,
            contributions=[*parts, *result.contributions],
            total=total,
            success=success,
        )
    )
    return success


def apply_effects(
    state: GameState,
    source: Creature,
    target: Creature,
    effects: list[Effect],
    origin: str,
    events: list[Event],
    *,
    at: Cell | None = None,
) -> None:
    """Apply effects from `source` to `target`. `at` is the chosen cell of a teleport."""
    for effect in effects:
        match effect:
            case DamageEffect():
                deal_damage(state, source, target, effect.amount, effect.damage_type, events)
            case HealEffect():
                rolled = evaluate(effect.amount, variables_for(source), state.dice)
                heal(target, rolled.total, events, source=source.id, dice=rolled.dice)
            case ApplyConditionEffect():
                if effect.condition in condition_ids(state, target):
                    continue
                target.conditions.append(
                    instance_for(
                        state, effect.until, condition=effect.condition, source=origin, caster=source, target=target
                    )
                )
                events.append(ConditionAdded(target=target.id, condition=effect.condition))
            case GrantActionEffect():
                target.budget.actions += 1
            case SaveEffect():
                dc = evaluate(effect.dc, variables_for(source), state.dice).total
                success = saving_throw(state, target, effect.ability, dc, events)
                branch = effect.on_success if success else effect.on_failure
                apply_effects(state, source, target, branch, origin, events, at=at)
            case PushEffect():
                push(state, source, target, effect.distance_ft, events)
            case TeleportEffect():
                _teleport(source, at, origin, events)


def _teleport(creature: Creature, at: Cell | None, origin: str, events: list[Event]) -> None:
    """Move the creature to the chosen cell. A teleport provokes no opportunity attacks."""
    if at is None:
        msg = f"{origin} teleports but no cell was chosen"
        raise ValueError(msg)
    from_cell = creature.position
    creature.position = at
    events.append(Teleported(actor=creature.id, from_cell=from_cell, to=at))


def _sign(value: int) -> int:
    return (value > 0) - (value < 0)


def push(state: GameState, source: Creature, target: Creature, distance_ft: int, events: list[Event]) -> None:
    """Move the target straight away from the source, cell by cell, stopping before a wall or any living creature.

    The push provokes no opportunity attacks.
    """
    step = (_sign(target.position[0] - source.position[0]), _sign(target.position[1] - source.position[1]))
    if step == (0, 0):
        return
    occupied = {c.position for c in state.creatures.values() if c.is_alive and c.id != target.id}
    path: list[Cell] = []
    position = target.position
    for _ in range(distance_ft // FEET_PER_SQUARE):
        cell = (position[0] + step[0], position[1] + step[1])
        if not can_step(state.grid, position, cell) or cell in occupied:
            break
        path.append(cell)
        position = cell
    if path:
        target.position = position
        events.append(Pushed(actor=target.id, by=source.id, path=path))
