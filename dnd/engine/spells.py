"""Spells: attack profiles, cast options and the resolution of single-target spells."""

from dnd.content import SpellDef
from dnd.engine.abilities import ability_mod
from dnd.engine.choices import CastChoice, CastOption, Option
from dnd.engine.combat import apply_effects, deal_damage, resolve_attack
from dnd.engine.events import Contribution, Event, ResourceSpent, SpellCast
from dnd.engine.geometry import distance_ft, line_of_sight
from dnd.engine.profiles import AttackProfile
from dnd.engine.state import Creature, GameState
from dnd.engine.visibility import knows

_MELEE_REACH_FT = 5
_SINGLE_TARGET_KINDS = ("self", "creature", "creatures")


def _slot_resource(slot: int) -> str:
    return f"spell_slot_{slot}"


def damage_expression(caster: Creature, spell: SpellDef, slot: int | None) -> str:
    """The damage dice of a cast: cantrips scale with the caster level, leveled spells with the slot."""
    if spell.damage is None:
        msg = f"spell {spell.id} deals no damage"
        raise ValueError(msg)
    if spell.level == 0:
        tiers = [level for level in spell.cantrip_scaling if level <= caster.level]
        return str(spell.cantrip_scaling[max(tiers)]) if tiers else str(spell.damage.amount)
    extra_levels = (slot or spell.level) - spell.level
    if spell.upcast is None or spell.upcast.damage is None or extra_levels == 0:
        return str(spell.damage.amount)
    dice, sides = spell.upcast.damage.split("d")
    return f"{spell.damage.amount} + {int(dice) * extra_levels}d{sides}"


def spell_profile(caster: Creature, spell: SpellDef, slot: int | None) -> AttackProfile:
    """The attack profile of a spell attack: spell attack bonus, spell range, scaled damage."""
    if spell.damage is None or spell.attack is None:
        msg = f"spell {spell.id} is not a damaging spell attack"
        raise ValueError(msg)
    parts = [Contribution(source="proficiency", kind="add", value=caster.proficiency_bonus)]
    if caster.spell_ability is not None:
        modifier = ability_mod(caster.abilities[caster.spell_ability])
        parts.append(Contribution(source=f"{caster.spell_ability}_mod", kind="add", value=modifier))
    melee = spell.attack == "melee"
    return AttackProfile(
        id=spell.id,
        name=spell.name,
        kind=spell.attack,
        to_hit=sum(part.value or 0 for part in parts),
        to_hit_parts=parts,
        reach_ft=spell.range_ft if melee else _MELEE_REACH_FT,
        normal_range_ft=None if melee else spell.range_ft,
        long_range_ft=None if melee else spell.range_ft,
        damage=damage_expression(caster, spell, slot),
        damage_parts=[],
        damage_type=spell.damage.damage_type,
        on_hit=spell.effects,
        weapon=None,
        source="spell",
        rules=spell.rules,
    )


def can_cast(actor: Creature, spell: SpellDef) -> list[int]:
    """The slot levels the actor can cast the spell with. A cantrip returns `[0]`, an unaffordable spell `[]`."""
    budget = actor.budget
    has_cost = {
        "action": budget.actions >= 1,
        "bonus_action": budget.bonus_actions >= 1,
        "reaction": budget.reaction_available,
        "free": True,
    }[spell.cost]
    if not has_cost:
        return []
    if budget.cast_bonus_action_spell and (spell.cost != "action" or spell.level > 0):
        return []
    if budget.cast_leveled_action_spell and spell.cost == "bonus_action":
        return []
    if spell.level == 0:
        return [0]
    return [level for level in range(spell.level, 10) if actor.resources.get(_slot_resource(level), 0) >= 1]


def _in_spell_range(state: GameState, actor: Creature, target: Creature, spell: SpellDef) -> bool:
    if distance_ft(actor.position, target.position) > spell.range_ft:
        return False
    return spell.attack == "melee" or line_of_sight(state.grid, actor.position, target.position)


def _targets_of(state: GameState, actor: Creature, spell: SpellDef) -> list[str]:
    if spell.target.type == "self":
        return [actor.id]
    return [
        target.id
        for target in state.creatures.values()
        if target.is_alive
        and target.party != actor.party
        and _in_spell_range(state, actor, target, spell)
        and (spell.target.type == "creature" or knows(state, actor.party, target))
    ]


def _target_counts(spell: SpellDef, slots: list[int]) -> dict[int, int]:
    if spell.target.type != "creatures":
        return {}
    extra_per_level = spell.upcast.count if spell.upcast is not None else 0
    return {slot: spell.target.count + extra_per_level * max(0, slot - spell.level) for slot in slots or [0]}


def cast_options(state: GameState, actor: Creature) -> list[CastOption]:
    """One option per single-target spell the actor can afford and aim at something."""
    options = []
    for spell in actor.spells:
        if spell.target.type not in _SINGLE_TARGET_KINDS:
            continue
        slots = can_cast(actor, spell)
        if not slots:
            continue
        targets = _targets_of(state, actor, spell)
        if not targets:
            continue
        options.append(
            CastOption(
                label=f"Cast {spell.name}",
                cost=spell.cost,
                spell=spell.id,
                level=spell.level,
                slots=[slot for slot in slots if slot > 0],
                target=spell.target.type,
                targets=targets,
                count=_target_counts(spell, [slot for slot in slots if slot > 0]),
                range_ft=spell.range_ft,
            )
        )
    return options


def is_offered(options: list[Option], actor_id: str, choice: CastChoice) -> bool:
    """True if the cast matches an offered option: slot, number of targets and each target."""
    option = next((o for o in options if isinstance(o, CastOption) and o.spell == choice.spell), None)
    if option is None:
        return False
    slot_fits = choice.slot is None if option.level == 0 else choice.slot in option.slots
    match option.target:
        case "self":
            targets_fit = choice.targets in ([], [actor_id])
        case "creature":
            targets_fit = len(choice.targets) == 1 and choice.targets[0] in option.targets
        case "creatures":
            targets_fit = len(choice.targets) == option.count.get(choice.slot or 0) and all(
                target in option.targets for target in choice.targets
            )
        case _:
            targets_fit = False
    return slot_fits and targets_fit


def resolve_cast(state: GameState, actor: Creature, choice: CastChoice, events: list[Event]) -> None:
    """Spend the slot, then resolve the spell on each target in order. A dead target is skipped."""
    spell = next(spell for spell in actor.spells if spell.id == choice.spell)
    events.append(SpellCast(actor=actor.id, spell=spell.id, slot=choice.slot))
    if choice.slot is not None:
        resource = _slot_resource(choice.slot)
        actor.resources[resource] -= 1
        events.append(ResourceSpent(actor=actor.id, resource=resource, remaining=actor.resources[resource]))
    level = choice.slot or 0
    target_ids = [actor.id] if spell.target.type == "self" else choice.targets
    profile = spell_profile(actor, spell, choice.slot) if spell.attack is not None else None
    for target_id in target_ids:
        target = state.creatures[target_id]
        if target.dead:
            continue
        if profile is not None:
            resolve_attack(state, actor, target, profile, events, spell=spell, spell_level=level)
            continue
        if spell.damage is not None:
            expression = damage_expression(actor, spell, choice.slot)
            deal_damage(state, actor, target, expression, spell.damage.damage_type, events, spell_level=level)
        if target.is_alive:
            apply_effects(state, actor, target, spell.effects, spell.id, events)
