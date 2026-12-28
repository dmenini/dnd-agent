"""Spells: attack profiles, cast options, aims, and the resolution of single-target, area and cell spells."""

import re
from typing import Literal

from dnd.content import (
    ApplyConditionEffect,
    Cell,
    Effect,
    RemoveConditionEffect,
    RoundsUntil,
    SaveEffect,
    SpellDef,
    TargetSide,
)
from dnd.content.schema.spells import (
    AreaTarget,
    CellTarget,
    ChosenTarget,
    CreaturesTarget,
    CreatureTarget,
    SelfTarget,
    SpellSave,
)
from dnd.engine.abilities import ability_mod, variables_for
from dnd.engine.areas import DIRECTIONS, Direction, area_cells, blocked_indexes, line_cells, template
from dnd.engine.choices import AimChoice, AimOption, CastChoice, CastOption, IllegalChoice, Option
from dnd.engine.combat import apply_damage, apply_effects, deal_damage, heal, resolve_attack, roll_damage, saving_throw
from dnd.engine.durations import end_concentration, has_linked_instance
from dnd.engine.events import Contribution, Event, ResourceSpent, SpellCast
from dnd.engine.expressions import evaluate
from dnd.engine.geometry import FEET_PER_SQUARE, NEIGHBOR_ORDER, distance_ft, line_of_sight
from dnd.engine.modifiers import Query, query
from dnd.engine.predicates import is_targetable, occupies_cell
from dnd.engine.profiles import AttackProfile
from dnd.engine.state import Concentration, Creature, GameState
from dnd.engine.stealth import is_hidden
from dnd.engine.visibility import knows

_MELEE_REACH_FT = 5
_DIRECTION_BY_STEP: dict[Cell, Direction] = dict(zip(NEIGHBOR_ORDER, DIRECTIONS, strict=True))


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
    upcast = spell.upcast.damage if spell.upcast is not None else None
    return _upcast(spell, slot, spell.damage.amount, upcast)


def _upcast(spell: SpellDef, slot: int | None, base: object, per_level: str | None) -> str:
    """The base expression plus the per-level dice for each slot level above the spell level."""
    extra_levels = (slot or spell.level) - spell.level
    if per_level is None or extra_levels == 0:
        return str(base)
    dice, sides = per_level.split("d")
    return f"{base} + {int(dice) * extra_levels}d{sides}"


def heal_expression(spell: SpellDef, slot: int | None) -> str:
    """The healing dice of a cast: the base healing plus the upcast dice for each slot level above the spell level."""
    if spell.heal is None:
        msg = f"spell {spell.id} heals nothing"
        raise ValueError(msg)
    return _upcast(spell, slot, spell.heal, spell.upcast.heal if spell.upcast is not None else None)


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


def _on_side(side: TargetSide, actor: Creature, target: Creature) -> bool:
    match side:
        case "enemy":
            return target.party != actor.party
        case "ally":
            return target.party == actor.party
        case "any":
            return True


def _targets_of(state: GameState, actor: Creature, spell: SpellDef) -> list[str]:
    if isinstance(spell.target, SelfTarget):
        return [actor.id]
    chosen = spell.target if isinstance(spell.target, ChosenTarget) else None
    side = chosen.side if chosen is not None else "enemy"
    creature_types = chosen.creature_types if chosen is not None else []
    return [
        target.id
        for target in state.creatures.values()
        if target.is_alive
        and is_targetable(target)
        and _on_side(side, actor, target)
        and (not creature_types or target.creature_type in creature_types)
        and _in_spell_range(state, actor, target, spell)
        and not (target.party != actor.party and is_hidden(target))
        and ((isinstance(spell.target, CreatureTarget) and spell.save is None) or knows(state, actor.party, target))
    ]


def _target_counts(spell: SpellDef, slots: list[int]) -> dict[int, int]:
    if not isinstance(spell.target, CreaturesTarget):
        return {}
    extra_per_level = spell.upcast.count if spell.upcast is not None else 0
    return {slot: spell.target.count + extra_per_level * max(0, slot - spell.level) for slot in slots or [0]}


def cast_options(state: GameState, actor: Creature) -> list[CastOption]:
    """One option per spell the actor can afford: single-target spells need a target, area and cell spells do not."""
    options = []
    for spell in actor.spells:
        slots = can_cast(actor, spell)
        if not slots:
            continue
        leveled_slots = [slot for slot in slots if slot > 0]
        targets: list[str] = []
        if isinstance(spell.target, SelfTarget | ChosenTarget):
            targets = _targets_of(state, actor, spell)
            if not targets:
                continue
        cures = _cures_of(state, spell, targets)
        if cures is not None:
            targets = list(cures)
            if not targets:
                continue
        area = spell.target if isinstance(spell.target, AreaTarget) else None
        options.append(
            CastOption(
                label=f"Cast {spell.name}",
                cost=spell.cost,
                spell=spell.id,
                level=spell.level,
                slots=leveled_slots,
                target=spell.target.type,
                targets=targets,
                count=_target_counts(spell, leveled_slots),
                distinct=isinstance(spell.target, CreaturesTarget) and not spell.target.repeat,
                shape=area.shape if area is not None else None,
                size_ft=area.size_ft if area is not None else None,
                range_ft=spell.range_ft,
                cures=cures or {},
                creature_types=list(spell.target.creature_types) if isinstance(spell.target, ChosenTarget) else [],
                cure_conditions=list(dict.fromkeys(_listed_cures(spell))),
                effect=_effect_kind(spell),
                name=spell.name,
                school=spell.school,
                description=spell.description,
                damage=f"{spell.damage.amount} {spell.damage.damage_type}" if spell.damage is not None else None,
                heal=_heal_text(actor, spell),
                side=spell.target.side if isinstance(spell.target, ChosenTarget) else None,
            )
        )
    return options


def _heal_text(actor: Creature, spell: SpellDef) -> str | None:
    """The healing dice with the caster's modifiers filled in, for example "1d8 + 3"."""
    if spell.heal is None:
        return None
    text = str(spell.heal)
    for name, value in variables_for(actor).items():
        text = re.sub(rf"\b{name}\b", str(value), text)
    return text.replace("+ -", "- ")


def _effect_kind(spell: SpellDef) -> Literal["damage", "heal", "buff", "control", "cure", "other"]:
    """What the spell is for, so that clients and agents can pick spells without reading spell definitions."""
    if spell.heal is not None:
        return "heal"
    if spell.damage is not None:
        return "damage"
    if _listed_cures(spell):
        return "cure"
    ally_side = isinstance(spell.target, ChosenTarget) and spell.target.side == "ally"
    if spell.concentration and ally_side:
        return "buff"
    if spell.save is not None and any(isinstance(effect, ApplyConditionEffect) for effect in spell.effects):
        return "control"
    return "other"


def _listed_cures(spell: SpellDef) -> list[str]:
    return [
        condition
        for effect in spell.effects
        if isinstance(effect, RemoveConditionEffect)
        for condition in effect.conditions
    ]


def _cures_of(state: GameState, spell: SpellDef, targets: list[str]) -> dict[str, list[str]] | None:
    """For a spell that removes conditions: each target with the listed ones it bears. None for other spells."""
    listed = _listed_cures(spell)
    if not listed:
        return None
    cures = {}
    for target_id in targets:
        if found := _cures_borne(state.creatures[target_id], listed):
            cures[target_id] = found
    return cures


def _cures_borne(target: Creature, listed: list[str]) -> list[str]:
    """The listed conditions the target bears, in listed order, once each."""
    borne = {active.condition for active in target.conditions}
    return [condition for condition in dict.fromkeys(listed) if condition in borne]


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
            wanted = option.count.get(choice.slot or 0, 0)
            count_fits = (
                0 < len(choice.targets) <= wanted and len(set(choice.targets)) == len(choice.targets)
                if option.distinct
                else len(choice.targets) == wanted
            )
            targets_fit = count_fits and all(target in option.targets for target in choice.targets)
        case "area" | "cell":
            targets_fit = choice.targets == []
    return slot_fits and targets_fit and _cure_fits(option, actor_id, choice)


def _cure_fits(option: CastOption, actor_id: str, choice: CastChoice) -> bool:
    """A cure names a condition its target bears. With exactly one, the choice may leave it out."""
    if not option.cures:
        return choice.condition is None
    borne = [option.cures.get(target_id, []) for target_id in choice.targets or [actor_id]]
    if choice.condition is None:
        return all(len(found) == 1 for found in borne)
    return all(choice.condition in found for found in borne)


def _announce(actor: Creature, spell: SpellDef, slot: int | None, events: list[Event]) -> None:
    """Report the cast and spend its slot."""
    events.append(SpellCast(actor=actor.id, spell=spell.id, slot=slot))
    if slot is not None:
        resource = _slot_resource(slot)
        actor.resources[resource] -= 1
        events.append(ResourceSpent(actor=actor.id, resource=resource, remaining=actor.resources[resource]))


def _resolve_save(
    state: GameState,
    actor: Creature,
    target: Creature,
    spell: SpellDef,
    save: SpellSave,
    slot: int | None,
    dc: int,
    events: list[Event],
) -> None:
    """One target saves against the spell: full damage and effects on a failure, maybe half damage on a success."""
    saved = saving_throw(state, target, save.ability, dc, events, purpose="spell", source=actor)
    if spell.damage is not None and (not saved or save.half_on_success):
        rolled = roll_damage(state, actor, damage_expression(actor, spell, slot), spell_level=slot or 0)
        total = rolled.total // 2 if saved else rolled.total
        apply_damage(state, actor, target, total, rolled.dice, spell.damage.damage_type, events, spell=spell)
    if not saved and target.is_alive:
        apply_effects(
            state, actor, target, spell.effects, spell.id, events, save_dc=dc, spell=spell, spell_level=slot or 0
        )


def _resolve_heal(
    state: GameState, caster: Creature, target: Creature, spell: SpellDef, slot: int | None, events: list[Event]
) -> None:
    """Roll the healing, add the healing rules of the caster and heal the target."""
    level = slot or 0
    rolled = evaluate(heal_expression(spell, slot), variables_for(caster, spell_level=level), state.dice)
    bonus = query(state, Query(kind="healing", actor=caster.id, target=target.id, spell=spell, spell_level=level))
    heal(state, target, rolled.total + bonus.add, events, source=caster.id, dice=rolled.dice)


def _rounds_until(effects: list[Effect]) -> int | None:
    """The duration in rounds of the first timed condition among the effects, also inside saves."""
    for effect in effects:
        if isinstance(effect, ApplyConditionEffect) and isinstance(effect.until, RoundsUntil):
            return effect.until.rounds
        if isinstance(effect, SaveEffect) and (found := _rounds_until([*effect.on_success, *effect.on_failure])):
            return found
    return None


def _begin_concentration(state: GameState, caster: Creature, spell: SpellDef, events: list[Event]) -> None:
    """End the previous concentration of the caster and start this spell's."""
    end_concentration(state, caster, "new_spell", events)
    rounds = _rounds_until(spell.effects)
    caster.concentration = Concentration(spell=spell.id, ends_round=None if rounds is None else state.round + rounds)


def resolve_cast(state: GameState, actor: Creature, choice: CastChoice, events: list[Event]) -> None:
    """Spend the slot, then resolve the spell on each target in order. A dead target is skipped.

    A concentration spell first ends the caster's previous one. If no target ends up bearing it, it ends again.
    """
    spell = next(spell for spell in actor.spells if spell.id == choice.spell)
    if spell.concentration:
        _begin_concentration(state, actor, spell, events)
    _announce(actor, spell, choice.slot, events)
    level = choice.slot or 0
    target_ids = [actor.id] if isinstance(spell.target, SelfTarget) else choice.targets
    profile = spell_profile(actor, spell, choice.slot) if spell.attack is not None else None
    dc = variables_for(actor)["spell_dc"]
    for target_id in target_ids:
        target = state.creatures[target_id]
        if target.dead:
            continue
        if profile is not None:
            resolve_attack(state, actor, target, profile, events, spell=spell, spell_level=level)
            continue
        if spell.save is not None:
            _resolve_save(state, actor, target, spell, spell.save, choice.slot, dc, events)
            continue
        if spell.damage is not None:
            expression = damage_expression(actor, spell, choice.slot)
            deal_damage(
                state, actor, target, expression, spell.damage.damage_type, events, spell=spell, spell_level=level
            )
        if spell.heal is not None:
            _resolve_heal(state, actor, target, spell, choice.slot, events)
        if target.is_alive:
            cure = choice.condition or _sole_cure(target, spell)
            apply_effects(
                state, actor, target, spell.effects, spell.id, events, spell=spell, spell_level=level, cure=cure
            )
    if spell.concentration and not has_linked_instance(state, actor):
        end_concentration(state, actor, "no_targets", events)


def _sole_cure(target: Creature, spell: SpellDef) -> str | None:
    """The one listed condition the target bears, if it bears exactly one."""
    found = _cures_borne(target, _listed_cures(spell))
    return found[0] if len(found) == 1 else None


def needs_aim(spell: SpellDef) -> bool:
    """Area and cell spells are cast in two steps: the cast, then the aim."""
    return isinstance(spell.target, AreaTarget | CellTarget)


def _key(cell: Cell) -> str:
    return f"{cell[0]},{cell[1]}"


def _area(spell: SpellDef) -> AreaTarget:
    if not isinstance(spell.target, AreaTarget):
        msg = f"spell {spell.id} has no area"
        raise TypeError(msg)
    return spell.target


def _direction_to(origin: Cell, neighbor: Cell) -> Direction:
    direction = _DIRECTION_BY_STEP.get((neighbor[0] - origin[0], neighbor[1] - origin[1]))
    if direction is None:
        msg = f"{neighbor} is not next to {origin}"
        raise ValueError(msg)
    return direction


def hit_cells(state: GameState, actor: Creature, spell: SpellDef, at: Cell) -> frozenset[Cell]:
    """The cells a spell aimed at `at` affects: the area's cells, or the destination of a cell spell."""
    if isinstance(spell.target, CellTarget):
        return frozenset({at})
    area = _area(spell)
    if area.shape == "line":
        return frozenset(line_cells(state.grid, actor.position, at, area.size_ft))
    if area.shape == "sphere":
        origin = at if area.origin == "point" else actor.position
        return area_cells(state.grid, "sphere", area.size_ft, origin, None)
    direction = _direction_to(actor.position, at)
    return area_cells(state.grid, area.shape, area.size_ft, actor.position, direction)


def _cells_in_range(state: GameState, actor: Creature, range_ft: int) -> list[Cell]:
    """Floor cells within range of the actor, row by row."""
    steps = range_ft // FEET_PER_SQUARE
    x, y = actor.position
    grid = state.grid
    return [
        (cell_x, cell_y)
        for cell_y in range(max(0, y - steps), min(grid.height, y + steps + 1))
        for cell_x in range(max(0, x - steps), min(grid.width, x + steps + 1))
        if grid.is_floor((cell_x, cell_y))
    ]


def _teleport_cells(state: GameState, actor: Creature, spell: SpellDef) -> list[Cell]:
    """Floor cells within range that the caster sees and no creature the party knows of stands on."""
    occupied = {
        creature.position
        for creature in state.creatures.values()
        if occupies_cell(creature) and knows(state, actor.party, creature)
    }
    return [
        cell
        for cell in _cells_in_range(state, actor, spell.range_ft)
        if cell not in occupied and line_of_sight(state.grid, actor.position, cell)
    ]


def sculpt_max(state: GameState, caster: Creature, spell: SpellDef, slot: int | None) -> int:
    """How many creatures the caster may protect from the spell (Sculpt Spells); 0 without the rule."""
    request = Query(kind="sculpt_count", actor=caster.id, spell=spell, spell_level=slot or 0)
    return max(0, query(state, request).add)


def aim_option(state: GameState, actor: Creature, spell: SpellDef, slot: int | None) -> AimOption:
    """The aims of an area or cell spell. Built from walls, the caster and the range only, never from foes."""
    option = AimOption(
        label=f"Aim {spell.name}",
        name=spell.name,
        cost=spell.cost,
        spell=spell.id,
        slot=slot,
        sculpt_max=sculpt_max(state, actor, spell, slot),
    )
    if isinstance(spell.target, CellTarget):
        option.aims = {_key(cell): [] for cell in _teleport_cells(state, actor, spell)}
        return option
    area = _area(spell)
    if area.shape == "sphere" and area.origin == "point":
        option.template = list(template("sphere", area.size_ft, None))
        option.aims = {
            _key(cell): blocked_indexes(state.grid, "sphere", area.size_ft, cell, None)
            for cell in _cells_in_range(state, actor, spell.range_ft)
            if line_of_sight(state.grid, actor.position, cell)
        }
        return option
    if area.shape == "line":
        aimed = [cell for cell in _cells_in_range(state, actor, area.size_ft) if cell != actor.position]
    elif area.shape == "sphere":
        aimed = [actor.position]
    else:
        x, y = actor.position
        aimed = [(x + step_x, y + step_y) for step_x, step_y in NEIGHBOR_ORDER]
    for cell in aimed:
        hit = hit_cells(state, actor, spell, cell)
        if hit:
            option.cells[_key(cell)] = sorted(hit)
    return option


def check_aim(state: GameState, option: AimOption, caster: Creature, choice: AimChoice) -> None:
    """Raise `IllegalChoice` unless the aim is offered and the sculpted creatures are distinct, seen and few enough."""
    key = _key(choice.at)
    if key not in option.aims and key not in option.cells:
        msg = f"{option.spell} cannot be aimed at {choice.at}"
        raise IllegalChoice(msg)
    sculpt = choice.sculpt
    if len(set(sculpt)) != len(sculpt) or len(sculpt) > option.sculpt_max:
        msg = f"sculpt at most {option.sculpt_max} distinct creatures"
        raise IllegalChoice(msg)
    for creature_id in sculpt:
        creature = state.creatures.get(creature_id)
        if (
            creature is None
            or not knows(state, caster.party, creature)
            or not line_of_sight(state.grid, caster.position, creature.position)
        ):
            msg = f"cannot sculpt {creature_id}"
            raise IllegalChoice(msg)


def resolve_aim(
    state: GameState, actor: Creature, spell: SpellDef, slot: int | None, choice: AimChoice, events: list[Event]
) -> None:
    """Spend the slot and resolve an aimed spell: teleport the caster, or roll once and hit every creature in the area.

    Each creature in the area saves on its own: full damage and the spell's effects on a failure, half damage (if the
    spell allows it) on a success. Sculpted creatures are left out, dead ones skipped.
    """
    if spell.concentration:
        _begin_concentration(state, actor, spell, events)
    _announce(actor, spell, slot, events)
    if isinstance(spell.target, CellTarget):
        apply_effects(
            state, actor, actor, spell.effects, spell.id, events, at=choice.at, spell=spell, spell_level=slot or 0
        )
        if spell.concentration and not has_linked_instance(state, actor):
            end_concentration(state, actor, "no_targets", events)
        return
    cells = hit_cells(state, actor, spell, choice.at)
    level = slot or 0
    rolled = (
        roll_damage(state, actor, damage_expression(actor, spell, slot), spell_level=level)
        if spell.damage is not None
        else None
    )
    dc = variables_for(actor)["spell_dc"]
    half_on_success = spell.save is not None and spell.save.half_on_success
    for creature in sorted(state.creatures.values(), key=lambda c: c.id):
        if (
            creature.position not in cells
            or creature.dead
            or not is_targetable(creature)
            or creature.id in choice.sculpt
        ):
            continue
        saved = spell.save is not None and saving_throw(
            state, creature, spell.save.ability, dc, events, purpose="spell", source=actor
        )
        if rolled is not None and spell.damage is not None and (not saved or half_on_success):
            total = rolled.total // 2 if saved else rolled.total
            apply_damage(state, actor, creature, total, rolled.dice, spell.damage.damage_type, events, spell=spell)
        if not saved and creature.is_alive:
            apply_effects(state, actor, creature, spell.effects, spell.id, events, spell=spell, spell_level=level)
