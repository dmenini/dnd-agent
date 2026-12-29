"""Render the turn brief for an LLM-controlled NPC. Built from the party view and pending options only."""

from pydantic import BaseModel, ConfigDict

from dnd.agents.candidates import Candidate
from dnd.engine.choices import (
    AttackOption,
    CastOption,
    MoveOption,
    PendingChoice,
    SimpleOption,
    SummonAttackOption,
    SummonMoveOption,
    UseOption,
)
from dnd.engine.geometry import distance_ft
from dnd.engine.profiles import AttackProfile
from dnd.engine.view import ConditionEnd, CreatureView, PartyView, SightingView


class Persona(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    tactics: str = ""


def _attack_line(profile: AttackProfile) -> str:
    if profile.kind == "melee":
        reach = f"reach {profile.reach_ft} ft"
    else:
        reach = f"range {profile.normal_range_ft}/{profile.long_range_ft} ft"
    return (
        f"- {profile.id} ({profile.name}): {profile.to_hit:+d} to hit, {profile.damage} {profile.damage_type}, {reach}"
    )


def _creature_line(creature: CreatureView, origin: CreatureView) -> str:
    conditions = ", ".join(creature.conditions) or "none"
    distance = distance_ft(origin.position, creature.position)
    return (
        f"- {creature.id} ({creature.name}) at {creature.position}: {creature.health}, "
        f"conditions: {conditions}, {distance} ft away"
    )


def _sighting_line(sighting: SightingView, origin: CreatureView) -> str:
    distance = distance_ft(origin.position, sighting.cell)
    return f"- {sighting.creature} last seen at {sighting.cell} in round {sighting.round}, {distance} ft away"


def _condition_text(condition: str, ends: list[ConditionEnd]) -> str:
    end = next((end for end in ends if end.condition == condition), None)
    if end is None or end.end is None:
        return condition
    return f"{condition} until the {end.end.at} of {end.end.of}'s turn in round {end.end.round}"


def _you_section(actor: CreatureView, persona: Persona, pending: PendingChoice) -> list[str]:
    lines = ["# You", f"Name: {persona.name}"]
    if persona.tactics:
        lines.append(f"Tactics: {persona.tactics}")
    lines.append(f"Position: {actor.position}")
    if actor.details is not None:
        lines.append(f"HP: {actor.details.hp}/{actor.details.max_hp}, AC: {actor.details.ac}")
    ends = actor.details.condition_ends if actor.details is not None else []
    conditions = ", ".join(_condition_text(condition, ends) for condition in actor.conditions)
    lines.append(f"Conditions: {conditions or 'none'}")
    concentration = actor.details.concentration if actor.details is not None else None
    if concentration is not None:
        until = "" if concentration.ends_round is None else f" (ends round {concentration.ends_round})"
        lines.append(f"Concentrating: {concentration.spell}{until}")
    move = next((option for option in pending.options if isinstance(option, MoveOption)), None)
    lines.append(f"Movement: {move.label if move is not None else 'no movement left'}")
    lines.append("Attacks:")
    attacks = actor.details.attacks if actor.details is not None else []
    lines.extend(_attack_line(profile) for profile in attacks)
    swings = actor.details.attacks_per_action if actor.details is not None else 1
    if swings > 1:
        lines.append(f"Attacks per Attack action: {swings} (use up to that many attack steps, any listed attack)")
    actions = actor.details.actions if actor.details is not None else []
    if actions:
        lines.append("Abilities:")
        lines.extend(f"- {action.id} ({action.name}): {action.description}" for action in actions)
    return lines


def _cure_text(option: CastOption) -> str:
    if not option.cures:
        return ""
    listed = "; ".join(f"{target}: {', '.join(found)}" for target, found in option.cures.items())
    return f"; cures: {listed}; give condition = one of them"


def _cast_line(option: CastOption) -> str:
    slots = f"slots {', '.join(str(slot) for slot in option.slots)}" if option.slots else "cantrip"
    head = f"- cast {option.spell} ({option.label}): level {option.level}, {slots}"
    ally = "ally " if option.effect in {"heal", "buff", "cure"} else ""
    match option.target:
        case "creature":
            line = f"{head}, one {ally or 'target '}from: {', '.join(option.targets) or 'nobody'}"
            return line + _cure_text(option)
        case "creatures":
            counts = ", ".join(
                f"{f'slot {slot}' if slot else 'cantrip'}: {count}" for slot, count in sorted(option.count.items())
            )
            sources = f"from: {', '.join(option.targets) or 'nobody'}"
            if option.distinct:
                return f"{head}, give 1 to N distinct target ids ({counts}), {ally or 'target '}{sources}"
            return f"{head}, give exactly this many target ids ({counts}), the same id may repeat, {sources}"
        case "area":
            area = f"{option.shape} {option.size_ft} ft, range {option.range_ft} ft"
            return f"{head}, {area}; give focus = a creature id to hit"
        case "cell":
            return (
                f"{head}, teleport to a cell within {option.range_ft} ft; give focus = a candidate cell id such as P1"
            )
        case _:
            return f"{head}, on yourself"


def _attack_option_line(option: AttackOption) -> str:
    bonus = ", bonus action" if option.cost == "bonus_action" else ""
    targets = ", ".join(option.targets) or "nobody"
    return f"- attack {option.attack} ({option.label}{bonus}) on: {targets}"


def _summon_option_line(option: SummonAttackOption | SummonMoveOption) -> str:
    """A commanded summon: the fallback `BasicPolicy` commands it after the plan; a plan step cannot."""
    cost = "bonus action, once per turn" if option.cost == "bonus_action" else "free"
    if isinstance(option, SummonAttackOption):
        targets = ", ".join(option.targets) or "nobody"
        return f"- your summon {option.summon} can attack with {option.attack} ({cost}; not a plan step) on: {targets}"
    return f"- your summon {option.summon} can move ({cost}; not a plan step) to one of {len(option.reachable)} cells"


def _options_section(pending: PendingChoice) -> list[str]:
    lines = ["# Options now"]
    for option in pending.options:
        if isinstance(option, AttackOption):
            lines.append(_attack_option_line(option))
        elif isinstance(option, UseOption):
            cost = "" if option.cost == "action" else f", {option.cost.replace('_', ' ')}"
            lines.append(f"- use {option.action} ({option.label}{cost}) on: {', '.join(option.targets) or 'nobody'}")
        elif isinstance(option, CastOption):
            lines.append(_cast_line(option))
        elif isinstance(option, SummonAttackOption | SummonMoveOption):
            lines.append(_summon_option_line(option))
        elif isinstance(option, SimpleOption):
            bonus = "; set bonus = true" if option.cost == "bonus_action" else ""
            lines.append(f"- {option.type} ({option.label}){bonus}")
    return lines


def render_brief(
    view: PartyView,
    pending: PendingChoice,
    actor_id: str,
    persona: Persona,
    candidates: list[Candidate],
    memory: list[str],
) -> str:
    actor = next(creature for creature in view.creatures if creature.id == actor_id)
    allies = [creature for creature in view.creatures if creature.party == actor.party and creature.id != actor_id]
    enemies = [creature for creature in view.creatures if creature.party != actor.party and not creature.dead]
    lines = _you_section(actor, persona, pending)
    lines += ["", "# Allies", *(_creature_line(ally, actor) for ally in allies)]
    lines += ["", "# Enemies you can see", *(_creature_line(enemy, actor) for enemy in enemies)]
    lines += ["", "# Enemies last seen", *(_sighting_line(sighting, actor) for sighting in view.last_seen)]
    lines += ["", *_options_section(pending)]
    lines += ["", "# Where you can move"]
    lines += [f"{item.id} ({item.cell[0]},{item.cell[1]}): {', '.join(item.tags)}" for item in candidates]
    lines += ["", "# What happened recently", *memory]
    lines += ["", "Plan your turn: give the ordered steps, a short narration and your intent."]
    return "\n".join(lines)
