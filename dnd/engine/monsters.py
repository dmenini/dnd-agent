"""Build a creature from a monster stat block."""

from dnd.content import MemberDef, MonsterDef
from dnd.engine.abilities import expression_variables
from dnd.engine.features import fold_features
from dnd.engine.state import Creature


def build_monster(definition: MonsterDef, member: MemberDef, party_id: str) -> Creature:
    variables = expression_variables(definition.abilities, 0, definition.proficiency_bonus)
    grants = fold_features([(trait.id, trait) for trait in definition.traits], variables)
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
        rules=grants.rules,
        triggers=grants.triggers,
        actions=grants.actions,
        resources=grants.resources,
        max_resources=dict(grants.resources),
        bonus_simple_actions=grants.bonus_simple_actions,
        items={},
        resistances=list(definition.resistances),
        immunities=list(definition.immunities),
        vulnerabilities=list(definition.vulnerabilities),
    )
