"""Weapons, armor and consumables."""

from typing import Literal

from pydantic import Field, field_validator

from dnd.content.expressions import validate_expression
from dnd.content.schema.common import ContentModel, DamageType
from dnd.content.schema.effects import ActionDef


class WeaponDef(ContentModel):
    id: str = Field(description="Weapon id")
    name: str = Field(description="Display name")
    category: Literal["simple", "martial"] = Field(description="Proficiency category")
    kind: Literal["melee", "ranged"] = Field(description="Melee or ranged")
    damage: str = Field(description="Damage dice, e.g. 1d8")
    damage_type: DamageType = Field(description="Damage type")
    versatile_damage: str | None = Field(default=None, description="Damage dice when wielded with two hands")
    properties: list[
        Literal["ammunition", "finesse", "heavy", "light", "loading", "reach", "two_handed", "versatile"]
    ] = Field(default=[], description="Weapon properties")
    normal_range_ft: int | None = Field(default=None, description="Normal range in feet")
    long_range_ft: int | None = Field(default=None, description="Long range in feet")

    @field_validator("damage", "versatile_damage")
    @classmethod
    def _valid_damage(cls, value: str | None) -> str | None:
        if value is not None:
            validate_expression(value)
        return value


class ArmorDef(ContentModel):
    id: str = Field(description="Armor id")
    name: str = Field(description="Display name")
    category: Literal["light", "medium", "heavy", "shield"] = Field(description="Armor category")
    base_ac: int = Field(description="Base armor class (bonus for shields)")
    dex_cap: int | None = Field(default=None, description="Max Dexterity bonus; None means no cap")
    metal: bool = Field(default=False, description="Made of metal")


class ConsumableDef(ContentModel):
    id: str = Field(description="Consumable id")
    name: str = Field(description="Display name")
    description: str = Field(description="Rules text")
    use: ActionDef = Field(description="Action performed on use")
