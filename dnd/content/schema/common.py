"""Shared building blocks for content schemas."""

from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict

from dnd.content.expressions import validate_expression

Ability = Literal["str", "dex", "con", "int", "wis", "cha"]
DamageType = Literal[
    "acid",
    "bludgeoning",
    "cold",
    "fire",
    "force",
    "lightning",
    "necrotic",
    "piercing",
    "poison",
    "psychic",
    "radiant",
    "slashing",
    "thunder",
]

AttackKind = Literal["melee", "ranged"]
AreaShape = Literal["cone", "cube", "sphere", "line"]
SpellTargetKind = Literal["self", "creature", "creatures", "area", "cell"]

SpellSchool = Literal[
    "abjuration", "conjuration", "divination", "enchantment", "evocation", "illusion", "necromancy", "transmutation"
]


def check_expression[T: (int, str)](expression: T) -> T:
    validate_expression(expression)
    return expression


Expr = Annotated[int | str, AfterValidator(check_expression)]
"""An integer or a dice/arithmetic expression such as `1d10 + level`."""

Cell = tuple[int, int]
"""(x, y) grid cell. Origin is top-left and y grows downward."""


class ContentModel(BaseModel):
    """Base for all content models: unknown fields are errors and instances are immutable."""

    model_config = ConfigDict(extra="forbid", frozen=True)
