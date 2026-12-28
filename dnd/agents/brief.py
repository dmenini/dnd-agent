"""Render the turn brief for an LLM-controlled NPC. Built from the party view and pending options only."""

from pydantic import BaseModel, ConfigDict

from dnd.agents.candidates import Candidate
from dnd.engine.choices import AttackOption, CastOption, MoveOption, PendingChoice, SimpleOption, UseOption
from dnd.engine.geometry import distance_ft
from dnd.engine.profiles import AttackProfile
from dnd.engine.view import CreatureView, PartyView, SightingView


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


def _you_section(actor: CreatureView, persona: Persona, pending: PendingChoice) -> list[str]:
    lines = ["# You", f"Name: {persona.name}"]
    if persona.tactics:
        lines.append(f"Tactics: {persona.tactics}")
    lines.append(f"Position: {actor.position}")
    if actor.details is not None:
        lines.append(f"HP: {actor.details.hp}/{actor.details.max_hp}, AC: {actor.details.ac}")
    lines.append(f"Conditions: {', '.join(actor.conditions) or 'none'}")
    move = next((option for option in pending.options if isinstance(option, MoveOption)), None)
    lines.append(f"Movement: {move.label if move is not None else 'no movement left'}")
    lines.append("Attacks:")
    attacks = actor.details.attacks if actor.details is not None else []
    lines.extend(_attack_line(profile) for profile in attacks)
    return lines


def _cast_line(option: CastOption) -> str:
    slots = f"slots {', '.join(str(slot) for slot in option.slots)}" if option.slots else "cantrip"
    head = f"- cast {option.spell} ({option.label}): level {option.level}, {slots}"
    match option.target:
        case "creature":
            return f"{head}, one target from: {', '.join(option.targets) or 'nobody'}"
        case "creatures":
            counts = ", ".join(
                f"{f'slot {slot}' if slot else 'cantrip'}: {count}" for slot, count in sorted(option.count.items())
            )
            return (
                f"{head}, give exactly this many target ids ({counts}), the same id may repeat, "
                f"from: {', '.join(option.targets) or 'nobody'}"
            )
        case "area":
            area = f"{option.shape} {option.size_ft} ft, range {option.range_ft} ft"
            return f"{head}, {area}; give focus = a creature id to hit"
        case "cell":
            return (
                f"{head}, teleport to a cell within {option.range_ft} ft; give focus = a candidate cell id such as P1"
            )
        case _:
            return f"{head}, on yourself"


def _options_section(pending: PendingChoice) -> list[str]:
    lines = ["# Options now"]
    for option in pending.options:
        if isinstance(option, AttackOption):
            lines.append(f"- attack {option.attack} ({option.label}) on: {', '.join(option.targets) or 'nobody'}")
        elif isinstance(option, UseOption):
            lines.append(f"- use {option.action} ({option.label}) on: {', '.join(option.targets) or 'nobody'}")
        elif isinstance(option, CastOption):
            lines.append(_cast_line(option))
        elif isinstance(option, SimpleOption):
            lines.append(f"- {option.type} ({option.label})")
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
