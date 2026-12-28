"""Conditions such as prone or unconscious."""

from typing import Literal

from pydantic import Field

from dnd.content.schema.common import ContentModel
from dnd.content.schema.rules import Rule
from dnd.content.schema.triggers import TriggerDef


class ConditionDef(ContentModel):
    id: str = Field(description="Condition id")
    name: str = Field(description="Display name")
    description: str = Field(description="Rules text")
    incapacitated: bool = Field(default=False, description="Bearer cannot take actions or reactions")
    no_reactions: bool = Field(default=False, description="Bearer cannot take reactions")
    consumed_on: Literal["attacked"] | None = Field(
        default=None, description="The condition is used up by the next attack roll against the bearer"
    )
    rules: list[Rule] = Field(default=[], description="Rules active while the condition lasts")
    triggers: list[TriggerDef] = Field(default=[], description="Triggers active while the condition lasts")
    ends_when: list[str] = Field(default=[], description="The condition ends when the bearer gains any of these ids")
    bonus_attack: Literal["melee_weapon"] | None = Field(
        default=None, description="Bearer may attack as a bonus action with this kind of attack"
    )
    also_apply: list[str] = Field(default=[], description="Condition ids applied together with this one")
