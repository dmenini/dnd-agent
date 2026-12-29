"""Build a creature from a monster stat block."""

from dnd.content import MemberDef, MonsterDef
from dnd.content.schema.creatures import BonusSimpleType
from dnd.engine.abilities import ability_mod
from dnd.engine.expressions import evaluate
from dnd.engine.state import Creature, SourcedRule, SourcedTrigger


def build_monster(definition: MonsterDef, member: MemberDef, party_id: str) -> Creature:
    variables = {"level": 0, "proficiency_bonus": definition.proficiency_bonus, "spell_level": 0, "damage": 0}
    variables.update({f"{ability}_mod": ability_mod(score) for ability, score in definition.abilities.items()})
    resources = {
        resource.id: evaluate(resource.max, variables).total
        for trait in definition.traits
        for resource in trait.resources
    }
    bonus_simple_actions: list[BonusSimpleType] = list(
        dict.fromkeys(action for trait in definition.traits for action in trait.bonus_actions)
    )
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
        actions=[action for trait in definition.traits for action in trait.actions],
        resources=resources,
        max_resources=dict(resources),
        bonus_simple_actions=bonus_simple_actions,
        items={},
        resistances=list(definition.resistances),
        immunities=list(definition.immunities),
        vulnerabilities=list(definition.vulnerabilities),
    )
