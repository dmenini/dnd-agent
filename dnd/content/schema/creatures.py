"""Classes, features, characters and monsters."""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from dnd.content.schema.common import Ability, ContentModel, CreatureType, DamageType, Expr, Skill
from dnd.content.schema.effects import ActionDef, AttackDef
from dnd.content.schema.rules import Rule
from dnd.content.schema.triggers import TriggerDef

ABILITIES: tuple[str, ...] = ("str", "dex", "con", "int", "wis", "cha")
STANDARD_ARRAY: tuple[int, ...] = (15, 14, 13, 12, 10, 8)


def check_all_abilities(abilities: dict[Ability, int]) -> None:
    if set(abilities) != set(ABILITIES):
        msg = "abilities must contain exactly str, dex, con, int, wis and cha"
        raise ValueError(msg)


BonusSimpleType = Literal["dash", "disengage", "hide"]


class ResourceDef(ContentModel):
    id: str = Field(description="Resource id")
    max: Expr = Field(description="Maximum uses")
    recharge: Literal["short_rest", "long_rest"] = Field(description="When the resource refills")


class FeatureDef(ContentModel):
    id: str = Field(description="Feature id")
    name: str = Field(description="Display name")
    description: str = Field(description="Rules text")
    level: int = Field(default=1, description="Level at which the feature is gained")
    rules: list[Rule] = Field(default=[], description="Passive rules")
    triggers: list[TriggerDef] = Field(default=[], description="Effects applied when a hook fires for the owner")
    actions: list[ActionDef] = Field(default=[], description="Granted actions")
    resources: list[ResourceDef] = Field(default=[], description="Granted resources")
    options: list["FeatureDef"] = Field(default=[], description="A choice among options, e.g. fighting style")
    replaces: str | None = Field(
        default=None, description="Id of a feature of the same class or subclass that this one replaces when selected"
    )
    bonus_actions: list[BonusSimpleType] = Field(
        default=[], description="Simple actions the bearer may also take as a bonus action"
    )


FeatureDef.model_rebuild()


class Spellcasting(ContentModel):
    ability: Ability = Field(description="Spellcasting ability")
    slots: dict[int, list[int]] = Field(
        description="Class level to spell slots per spell level (index 0 is spell level 1)"
    )


class PackageDef(ContentModel):
    id: str = Field(description="Package id")
    name: str = Field(description="Display name")
    armor: str | None = Field(description="Worn armor id")
    shield: str | None = Field(description="Shield id")
    weapons: list[str] = Field(description="Weapon ids")
    items: dict[str, Annotated[int, Field(ge=0)]] = Field(default={}, description="Consumable id to count")


class SkillPicks(ContentModel):
    count: int = Field(ge=0, description="How many skills the hero picks")
    options: list[Skill] = Field(description="Skills to pick from; never a skill the class already grants")


class SpellPicks(ContentModel):
    cantrips: dict[int, int] = Field(description="Class level to the number of cantrips known")
    known: dict[int, int] = Field(description="Class level to the number of leveled spells known")
    options: list[str] = Field(description="Every spell id the class may hold, of any level")


class CreationDef(ContentModel):
    skills: SkillPicks = Field(description="Skill picks")
    expertise: int = Field(default=0, ge=0, description="Number of expertise picks")
    packages: list[PackageDef] = Field(description="Equipment packages to choose from")
    spells: SpellPicks | None = Field(default=None, description="Spell picks, for casters")
    recommended_abilities: dict[Ability, int] = Field(description="A permutation of the standard array")


def count_at(counts: dict[int, int], level: int) -> int:
    """The value at the highest key at or below `level`, else 0."""
    keys = [key for key in counts if key <= level]
    return counts[max(keys)] if keys else 0


class ClassDef(ContentModel):
    id: str = Field(description="Class id")
    name: str = Field(description="Display name")
    hit_die: int = Field(description="Hit die sides")
    saves: list[Ability] = Field(description="Saving throw proficiencies")
    armor_proficiencies: list[Literal["light", "medium", "heavy", "shield"]] = Field(description="Armor proficiencies")
    weapon_proficiencies: list[str] = Field(description="Weapon proficiencies: `simple`, `martial` or a weapon id")
    features: list[FeatureDef] = Field(description="Class features")
    subclass_level: int = Field(description="Level at which a subclass is chosen")
    skills: list[Skill] = Field(default=[], description="Skills every member of the class is proficient in")
    spellcasting: Spellcasting | None = Field(default=None, description="Spellcasting, if the class casts spells")
    creation: CreationDef | None = Field(default=None, description="What a player picks when creating a hero")


class SubclassDef(ContentModel):
    id: str = Field(description="Subclass id")
    class_id: str = Field(description="Parent class id")
    name: str = Field(description="Display name")
    features: list[FeatureDef] = Field(description="Subclass features")


class CharacterDef(ContentModel):
    id: str = Field(description="Character id")
    name: str = Field(description="Display name")
    class_id: str = Field(description="Class id")
    subclass_id: str | None = Field(description="Subclass id")
    level: int = Field(ge=1, le=20, description="Character level")
    abilities: dict[Ability, int] = Field(description="Ability scores (all six)")
    armor: str | None = Field(description="Worn armor id")
    shield: str | None = Field(description="Shield id")
    weapons: list[str] = Field(description="Weapon ids")
    items: dict[str, int] = Field(default={}, description="Consumable id to count")
    choices: dict[str, str] = Field(default={}, description="Feature id to chosen option id")
    speed_ft: int = Field(default=30, description="Walking speed in feet")
    spells: list[str] = Field(default=[], description="Known spell ids")
    skills: list[Skill] = Field(default=[], description="Skill proficiencies besides the class skills")
    expertise: list[Skill] = Field(default=[], description="Skills with doubled proficiency; each needs proficiency")

    @model_validator(mode="after")
    def _all_abilities(self) -> Self:
        check_all_abilities(self.abilities)
        return self


class MonsterDef(ContentModel):
    id: str = Field(description="Monster id")
    name: str = Field(description="Display name")
    creature_type: CreatureType = Field(description="Creature type, such as beast or undead")
    ac: int = Field(description="Armor class")
    hp: int = Field(description="Hit points")
    speed_ft: int = Field(description="Walking speed in feet")
    abilities: dict[Ability, int] = Field(description="Ability scores (all six)")
    proficiency_bonus: int = Field(description="Proficiency bonus")
    saves: list[Ability] = Field(default=[], description="Saving throw proficiencies")
    skills: list[Skill] = Field(default=[], description="Skill proficiencies")
    resistances: list[DamageType] = Field(default=[], description="Resisted damage types")
    immunities: list[DamageType] = Field(default=[], description="Immune damage types")
    vulnerabilities: list[DamageType] = Field(default=[], description="Vulnerable damage types")
    traits: list[FeatureDef] = Field(default=[], description="Passive traits")
    attacks: list[AttackDef] = Field(description="Attacks")
    attacks_per_action: int = Field(default=1, ge=1, le=4, description="Attacks per Attack action (Multiattack)")
    tactics: str = Field(default="", description="How the monster fights, as personality hints for an LLM controller")

    @model_validator(mode="after")
    def _all_abilities(self) -> Self:
        check_all_abilities(self.abilities)
        return self


def slot_row(class_def: ClassDef, level: int) -> list[int]:
    """The spell slots of a class at exactly `level`: empty for a non-caster or a level the class data lacks."""
    if class_def.spellcasting is None:
        return []
    return class_def.spellcasting.slots.get(level, [])
