"""Build a creature from a monster stat block."""

from dnd.content import MemberDef, MonsterDef
from dnd.engine.state import Creature, SourcedRule, SourcedTrigger


def build_monster(definition: MonsterDef, member: MemberDef, party_id: str) -> Creature:
    return Creature(
        id=member.id,
        name=definition.name,
        party=party_id,
        kind="monster",
        creature_type=definition.creature_type,
        ref=definition.id,
        level=0,
        abilities=definition.abilities,
        proficiency_bonus=definition.proficiency_bonus,
        saves=list(definition.saves),
        skills=list(definition.skills),
        expertise=[],
        max_hp=definition.hp,
        hp=definition.hp,
        speed_ft=definition.speed_ft,
        position=member.at,
        base_ac=definition.ac,
        armor=None,
        shield=None,
        weapons=[],
        weapon_proficiencies=[],
        armor_proficiencies=[],
        attacks=list(definition.attacks),
        attacks_per_action=definition.attacks_per_action,
        rules=[SourcedRule(source=trait.id, rule=rule) for trait in definition.traits for rule in trait.rules],
        triggers=[
            SourcedTrigger(source=trait.id, trigger=trigger)
            for trait in definition.traits
            for trigger in trait.triggers
        ],
        actions=[],
        resources={},
        items={},
        resistances=list(definition.resistances),
        immunities=list(definition.immunities),
        vulnerabilities=list(definition.vulnerabilities),
    )
