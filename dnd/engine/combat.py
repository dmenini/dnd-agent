"""Attacks, saving throws, damage and effects."""

from collections.abc import Callable, Collection, Mapping
from typing import Literal

from dnd.content import Cell, DamageType, Effect, SpellDef
from dnd.content.schema.effects import (
    ApplyConditionEffect,
    DamageEffect,
    GrantActionEffect,
    HealEffect,
    PushEffect,
    RemoveConditionEffect,
    SaveEffect,
    SplitHealEffect,
    SummonEffect,
    TeleportEffect,
)
from dnd.engine import summons, triggers  # a cycle with triggers: use module attributes only
from dnd.engine.abilities import variables_for
from dnd.engine.durations import (
    add_condition,
    end_concentration,
    end_linked_on_death,
    instance_for,
    remove_conditions,
)
from dnd.engine.events import (
    AttackRolled,
    Contribution,
    CreatureDowned,
    DamageDealt,
    Event,
    Healed,
    Pushed,
    Teleported,
)
from dnd.engine.expressions import Evaluated, evaluate
from dnd.engine.geometry import FEET_PER_SQUARE, can_step, distance_ft
from dnd.engine.modifiers import Query, query, roll_mode
from dnd.engine.predicates import ADJACENT_FT, RollOutcome, is_incapacitated, is_targetable, occupies_cell
from dnd.engine.profiles import AttackProfile
from dnd.engine.savingthrows import saving_throw
from dnd.engine.state import ActiveCondition, ActiveRepeatSave, Creature, DeathSaves, GameState
from dnd.engine.stats import armor_class, crit_threshold
from dnd.engine.stealth import reveal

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


def _adjust(
    state: GameState,
    target: Creature,
    source: Creature | None,
    damage_type: DamageType,
    amount: int,
    *,
    attack: AttackProfile | None = None,
    spell: SpellDef | None = None,
) -> tuple[int, Adjustment]:
    """Apply immunity, resistance and vulnerability. `damage_taken` rules see the attack and the spell, if any."""
    taken = query(
        state,
        Query(
            kind="damage_taken",
            actor=target.id,
            target=source.id if source is not None else None,
            attack=attack,
            spell=spell,
        ),
    )
    if damage_type in [*target.immunities, *taken.immune]:
        return 0, "immune"
    resisted = damage_type in [*target.resistances, *taken.resist]
    vulnerable = damage_type in [*target.vulnerabilities, *taken.vulnerable]
    if resisted and not vulnerable:
        return amount // 2, "resisted"
    if vulnerable and not resisted:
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
    remove_conditions(state, target, _keeps_unless_consumed(state), events)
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
    if target.party != attacker.party:
        attacker.add_mark("attacked_hostile")
    context = triggers.HookContext(attack=profile, outcome=RollOutcome(mode=d20.mode, hit=hit, crit=crit))
    triggers.fire(state, "made_attack", attacker, target, context, events)
    reveal(state, attacker, events)
    if not hit or target.dead:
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
    amount, adjustment = _adjust(state, target, attacker, profile.damage_type, raw_amount, attack=profile, spell=spell)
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
    take_damage(state, target, amount, crit, events, source=attacker, attack=profile)
    if target.is_alive and not attacker.dead:
        # rider damage carries no attack profile, so melee-filtered hooks such as Thorns skip it
        apply_effects(state, attacker, target, profile.on_hit, profile.id, events, spell=spell, spell_level=spell_level)


def deal_damage(  # noqa: PLR0913
    state: GameState,
    source: Creature,
    target: Creature,
    amount: int | str,
    damage_type: DamageType,
    events: list[Event],
    *,
    spell: SpellDef | None = None,
    spell_level: int = 0,
    extra_variables: Mapping[str, int] | None = None,
    from_trigger: bool = False,
    crit: bool = False,
) -> None:
    """Roll damage with the source's variables, apply resistance, immunity or vulnerability, and take it.

    `crit` doubles the dice.
    """
    rolled = roll_damage(state, source, amount, spell_level=spell_level, extra_variables=extra_variables, crit=crit)
    apply_damage(
        state, source, target, rolled.total, rolled.dice, damage_type, events, spell=spell, from_trigger=from_trigger
    )


def roll_damage(
    state: GameState,
    source: Creature,
    amount: int | str,
    *,
    spell_level: int = 0,
    extra_variables: Mapping[str, int] | None = None,
    crit: bool = False,
) -> Evaluated:
    """Roll a damage expression with the source's variables. An area spell rolls once for all its targets.

    `extra_variables` adds expression variables, such as `damage` in a trigger.
    """
    variables = {**variables_for(source, spell_level=spell_level), **(extra_variables or {})}
    return evaluate(amount, variables, state.dice, crit=crit)


def apply_damage(
    state: GameState,
    source: Creature,
    target: Creature,
    total: int,
    dice: list[int],
    damage_type: DamageType,
    events: list[Event],
    *,
    spell: SpellDef | None = None,
    from_trigger: bool = False,
) -> None:
    """Apply resistance, immunity or vulnerability to rolled damage, report it and take it.

    This damage carries no attack profile, so melee-filtered hooks such as Thorns skip it.
    """
    raw_amount = max(0, total)
    adjusted, adjustment = _adjust(state, target, source, damage_type, raw_amount, spell=spell)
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
    take_damage(
        state,
        target,
        adjusted,
        False,  # noqa: FBT003
        events,
        source=source,
        from_trigger=from_trigger,
    )


def take_damage(
    state: GameState,
    target: Creature,
    amount: int,
    crit: bool,  # noqa: FBT001
    events: list[Event],
    *,
    source: Creature | None = None,
    attack: AttackProfile | None = None,
    from_trigger: bool = False,
) -> None:
    """Reduce hit points and apply the 0-HP rules, then fire `took_damage` and `dealt_damage`.

    Zero damage is not taking damage, so it fires nothing. Damage from a trigger fires no damage hooks again,
    so two creatures that answer damage with damage cannot loop.
    """
    if target.dead or amount <= 0:
        return
    reveal(state, target, events)
    target.add_mark("took_damage")
    if target.hp == 0:
        _damage_while_down(state, target, amount, crit, events)
    else:
        _lose_hit_points(state, target, amount, events)
    if from_trigger:
        return
    context = triggers.HookContext(attack=attack, damage=amount)
    triggers.fire(state, "took_damage", target, source, context, events)
    if source is not None:
        triggers.fire(state, "dealt_damage", source, target, context, events)


def _lose_hit_points(state: GameState, target: Creature, amount: int, events: list[Event]) -> None:
    """Reduce hit points from above 0: monsters at 0 die, characters fall unconscious or die of massive damage."""
    previous_hp = target.hp
    target.hp = max(0, target.hp - amount)
    if target.hp > 0:
        _concentration_check(state, target, amount, events)
        return
    if target.kind == "monster" or amount - previous_hp >= target.max_hp:
        target.dead = True
        end_concentration(state, target, "dead", events)
        end_linked_on_death(state, target, events)
    else:
        _add_dying_condition(state, target, "unconscious", events)
        _add_dying_condition(state, target, "prone", events)
        target.death_saves = DeathSaves()
    events.append(CreatureDowned(target=target.id, dead=target.dead))


def _concentration_check(state: GameState, target: Creature, amount: int, events: list[Event]) -> None:
    """A concentrating creature that took damage rolls a Constitution save, DC 10 or half the damage."""
    if target.concentration is None:
        return
    if not saving_throw(state, target, "con", max(10, amount // 2), events, purpose="concentration"):
        end_concentration(state, target, "damage", events)


def _damage_while_down(state: GameState, target: Creature, amount: int, crit: bool, events: list[Event]) -> None:  # noqa: FBT001
    """Damage at 0 HP: massive damage kills; otherwise add failures, restarting the saves of a stable creature."""
    if target.death_saves.stable:
        target.death_saves = DeathSaves()
    saves = target.death_saves
    saves.failures = min(DEATH_SAVES_NEEDED, saves.failures + (2 if crit else 1))
    if amount >= target.max_hp or saves.failures >= DEATH_SAVES_NEEDED:
        target.dead = True
        events.append(CreatureDowned(target=target.id, dead=True))
        end_linked_on_death(state, target, events)


def _add_dying_condition(state: GameState, target: Creature, condition: str, events: list[Event]) -> None:
    add_condition(state, target, ActiveCondition(condition=condition, source="dying"), events)


def heal(
    state: GameState,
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
        remove_unconscious(state, target, events)


def remove_unconscious(state: GameState, target: Creature, events: list[Event]) -> None:
    remove_conditions(state, target, lambda active: active.condition != "unconscious", events)


def _keeps_unless_consumed(state: GameState) -> Callable[[ActiveCondition], bool]:
    """Keep every instance except those a roll against the bearer uses up."""

    def keep(active: ActiveCondition) -> bool:
        definition = state.conditions.get(active.condition)
        return definition is None or definition.consumed_on != "attacked"

    return keep


def _remove_listed(
    state: GameState, target: Creature, effect: RemoveConditionEffect, events: list[Event], cure: str | None
) -> None:
    removed = effect.conditions if cure is None else [cure]
    remove_conditions(state, target, lambda active: active.condition not in removed, events)


def _apply_condition(
    state: GameState,
    source: Creature,
    target: Creature,
    effect: ApplyConditionEffect,
    origin: str,
    save_dc: int | None,
    spell: SpellDef | None,
    events: list[Event],
) -> None:
    instance = instance_for(
        state, effect.until, condition=effect.condition, source=origin, caster=source, target=target
    )
    if spell is not None and spell.concentration:
        instance = instance.model_copy(update={"concentration": True})
    if effect.repeat_save is not None:
        instance = instance.model_copy(
            update={
                "repeat_save": ActiveRepeatSave(
                    ability=effect.repeat_save.ability,
                    at=effect.repeat_save.boundary,
                    dc=variables_for(source)["spell_dc"] if save_dc is None else save_dc,
                )
            }
        )
    add_condition(state, target, instance, events)


def _damage_type_of(effect: DamageEffect, attack: AttackProfile | None) -> DamageType:
    if effect.damage_type != "weapon":
        return effect.damage_type
    if attack is None:
        msg = "weapon damage needs the attack of the hook: content validation should have rejected this"
        raise RuntimeError(msg)
    return attack.damage_type


def apply_effects(  # noqa: C901, PLR0913
    state: GameState,
    source: Creature,
    target: Creature,
    effects: list[Effect],
    origin: str,
    events: list[Event],
    *,
    at: Cell | None = None,
    save_dc: int | None = None,
    spell: SpellDef | None = None,
    spell_level: int = 0,
    cure: str | None = None,
    extra_variables: Mapping[str, int] | None = None,
    from_trigger: bool = False,
    crit: bool = False,
    attack: AttackProfile | None = None,
) -> None:
    """Apply effects from `source` to `target`. `at` is the chosen cell of a teleport.

    `spell` and `spell_level` say which spell and slot the effects come from, if any.

    `cure` narrows a remove-condition effect to that one condition id.

    `save_dc` is the DC of the save these effects hang on, if any: a repeated save snapshots it.

    `extra_variables` adds expression variables for damage and heal amounts, such as `damage` in a trigger.

    `from_trigger` says that a trigger applies these effects, so their damage fires no damage hooks.

    `crit` doubles the dice of damage effects. `attack` is the attack of the hook: `weapon` damage takes its type.
    """
    extra = dict(extra_variables or {})
    for effect in effects:
        match effect:
            case DamageEffect():
                deal_damage(
                    state,
                    source,
                    target,
                    effect.amount,
                    _damage_type_of(effect, attack),
                    events,
                    spell=spell,
                    spell_level=spell_level,
                    extra_variables=extra,
                    from_trigger=from_trigger,
                    crit=crit,
                )
            case HealEffect():
                rolled = evaluate(
                    effect.amount, {**variables_for(source, spell_level=spell_level), **extra}, state.dice
                )
                heal(state, target, rolled.total, events, source=source.id, dice=rolled.dice)
            case SplitHealEffect():
                _split_heal(state, source, effect, events)
            case ApplyConditionEffect():
                _apply_condition(state, source, target, effect, origin, save_dc, spell, events)
            case RemoveConditionEffect():
                _remove_listed(state, target, effect, events, cure)
            case GrantActionEffect():
                target.budget.actions += 1
            case SaveEffect():
                dc = evaluate(effect.dc, {**variables_for(source, spell_level=spell_level), **extra}, state.dice).total
                success = saving_throw(state, target, effect.ability, dc, events, purpose="effect", source=source)
                branch = effect.on_success if success else effect.on_failure
                apply_effects(
                    state,
                    source,
                    target,
                    branch,
                    origin,
                    events,
                    at=at,
                    save_dc=dc,
                    spell=spell,
                    spell_level=spell_level,
                    cure=cure,
                    extra_variables=extra,
                    from_trigger=from_trigger,
                    crit=crit,
                    attack=attack,
                )
            case PushEffect():
                push(state, source, target, effect.distance_ft, events)
            case TeleportEffect():
                _teleport(source, at, origin, events)
            case SummonEffect():
                if spell is None:
                    msg = f"{origin} summons but has no spell"
                    raise ValueError(msg)
                summons.summon_creatures(state, source, spell, effect, at or source.position, events)


def _split_heal(state: GameState, user: Creature, effect: SplitHealEffect, events: list[Event]) -> None:
    """Share one rolled pool among the user's party within range: the most hurt first, no one above the cap."""
    rolled = evaluate(effect.amount, variables_for(user), state.dice)

    def missing(ally: Creature) -> int:
        return ally.max_hp - ally.hp

    order: dict[str, int] = {}
    for creature_id in [*state.turn_order, *state.creatures]:  # a commanded summon has no turn: it comes last
        order.setdefault(creature_id, len(order))
    allies = sorted(
        (
            ally
            for ally in state.creatures.values()
            if ally.party == user.party
            and ally.is_alive
            and is_targetable(ally)
            and distance_ft(user.position, ally.position) <= effect.range_ft
        ),
        key=lambda ally: (-missing(ally), order[ally.id]),
    )
    pool = rolled.total
    for ally in allies:
        share = min(pool, max(0, int(ally.max_hp * effect.cap_fraction) - ally.hp))
        if share <= 0:
            continue
        pool -= share
        heal(state, ally, share, events, source=user.id, dice=rolled.dice)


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
    occupied = {c.position for c in state.creatures.values() if occupies_cell(c) and c.id != target.id}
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
