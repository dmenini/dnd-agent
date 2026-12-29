"""Conditions under which a rule applies. Evaluated against the query's actor and target."""

from typing import Annotated, Literal

from pydantic import Field

from dnd.content.schema.common import Ability, ContentModel, SpellSchool

RollMode = Literal["normal", "advantage", "disadvantage"]

Mark = Literal["attacked_hostile", "took_damage"]


class WearingArmor(ContentModel):
    type: Literal["wearing_armor"] = Field(description="Actor wears non-shield armor")


class WieldingShield(ContentModel):
    type: Literal["wielding_shield"] = Field(description="Actor wields a shield")


class AttackIsMelee(ContentModel):
    type: Literal["attack_is_melee"] = Field(description="The attack is a melee attack")


class AttackIsRanged(ContentModel):
    type: Literal["attack_is_ranged"] = Field(description="The attack is a ranged attack")


class WieldingOneHandedMeleeOnly(ContentModel):
    type: Literal["wielding_one_handed_melee_only"] = Field(
        description="Exactly one weapon in hand, melee and not two-handed (a shield is allowed)"
    )


class SelfHasCondition(ContentModel):
    type: Literal["self_has_condition"] = Field(description="Actor has the condition")
    condition: str = Field(description="Condition id")


class TargetHasCondition(ContentModel):
    type: Literal["target_has_condition"] = Field(description="Target has the condition")
    condition: str = Field(description="Condition id")


class AllyAdjacentToTarget(ContentModel):
    type: Literal["ally_adjacent_to_target"] = Field(
        description="An ally of the actor, not incapacitated, is within 5 ft of the target"
    )


class TargetWithin(ContentModel):
    type: Literal["target_within"] = Field(description="Distance from actor to target is at most `feet`")
    feet: int = Field(description="Maximum distance in feet")


class AttackIsWeapon(ContentModel):
    type: Literal["attack_is_weapon"] = Field(description="The attack is a weapon attack")


class TargetWearsMetalArmor(ContentModel):
    type: Literal["target_wears_metal_armor"] = Field(description="Target wears metal armor")


class SpellSchoolIs(ContentModel):
    type: Literal["spell_school"] = Field(description="The spell belongs to the school")
    school: SpellSchool = Field(description="Spell school")


class SpellIsArea(ContentModel):
    type: Literal["spell_is_area"] = Field(description="The spell affects an area")


class SpellMinLevel(ContentModel):
    type: Literal["spell_min_level"] = Field(description="The spell's own level (not the slot) is at least `level`")
    level: int = Field(description="Minimum spell level")


class Marked(ContentModel):
    type: Literal["marked"] = Field(description="The actor carries the mark since the end of its last turn")
    mark: Mark = Field(description="Mark name")


class AttackUsesAbility(ContentModel):
    type: Literal["attack_uses_ability"] = Field(description="The attack is rolled with the ability")
    ability: Ability = Field(description="Ability")


class ActorTurn(ContentModel):
    type: Literal["actor_turn"] = Field(description="It is the actor's own turn")


class AttackAvailable(ContentModel):
    type: Literal["attack_available"] = Field(
        description="The actor has an action left, or a bonus action with a bonus attack to take"
    )


class FirstAttackOfTurn(ContentModel):
    type: Literal["first_attack_of_turn"] = Field(description="The actor has made no attack yet this turn")


class SourceVisible(ContentModel):
    type: Literal["source_visible"] = Field(
        description="The query has a source the conscious actor itself has a line of sight to"
    )


class SelfIncapacitated(ContentModel):
    type: Literal["self_incapacitated"] = Field(description="The actor is incapacitated")


class AttackHit(ContentModel):
    type: Literal["attack_hit"] = Field(description="Only for made_attack: the attack roll hit")


class AttackRollMode(ContentModel):
    type: Literal["attack_roll_mode"] = Field(description="Only for made_attack: the d20 was rolled in this mode")
    mode: RollMode = Field(description="Roll mode after advantage and disadvantage cancel out")


class AttackIsFinesseOrRanged(ContentModel):
    type: Literal["attack_is_finesse_or_ranged"] = Field(
        description="The attack's weapon has the finesse property, or the attack is ranged"
    )


class AllOf(ContentModel):
    type: Literal["all"] = Field(description="All sub-predicates hold")
    of: list["Predicate"] = Field(description="Sub-predicates")


class AnyOf(ContentModel):
    type: Literal["any"] = Field(description="Any sub-predicate holds")
    of: list["Predicate"] = Field(description="Sub-predicates")


class Not(ContentModel):
    type: Literal["not"] = Field(description="The sub-predicate does not hold")
    of: "Predicate" = Field(description="Sub-predicate")


Predicate = Annotated[
    WearingArmor
    | WieldingShield
    | AttackIsMelee
    | AttackIsRanged
    | WieldingOneHandedMeleeOnly
    | SelfHasCondition
    | TargetHasCondition
    | AllyAdjacentToTarget
    | TargetWithin
    | AttackIsWeapon
    | TargetWearsMetalArmor
    | SpellSchoolIs
    | SpellIsArea
    | SpellMinLevel
    | Marked
    | AttackUsesAbility
    | ActorTurn
    | FirstAttackOfTurn
    | AttackAvailable
    | SourceVisible
    | SelfIncapacitated
    | AttackHit
    | AttackRollMode
    | AttackIsFinesseOrRanged
    | AllOf
    | AnyOf
    | Not,
    Field(discriminator="type"),
]

for _model in (AllOf, AnyOf, Not):
    _model.model_rebuild()
