"""Shared building blocks for content schemas."""

from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BaseModel, ConfigDict

from dnd.content.expressions import validate_expression

Ability = Literal["str", "dex", "con", "int", "wis", "cha"]
Skill = Literal[
    "acrobatics",
    "animal_handling",
    "arcana",
    "athletics",
    "deception",
    "history",
    "insight",
    "intimidation",
    "investigation",
    "medicine",
    "nature",
    "perception",
    "performance",
    "persuasion",
    "religion",
    "sleight_of_hand",
    "stealth",
    "survival",
]
SKILL_ABILITY: dict[Skill, Ability] = {
    "acrobatics": "dex",
    "animal_handling": "wis",
    "arcana": "int",
    "athletics": "str",
    "deception": "cha",
    "history": "int",
    "insight": "wis",
    "intimidation": "cha",
    "investigation": "int",
    "medicine": "wis",
    "nature": "int",
    "perception": "wis",
    "performance": "cha",
    "persuasion": "cha",
    "religion": "int",
    "sleight_of_hand": "dex",
    "stealth": "dex",
    "survival": "wis",
}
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
Boundary = Literal["start", "end"]
AreaShape = Literal["cone", "cube", "sphere", "line"]
SpellTargetKind = Literal["self", "creature", "creatures", "area", "cell"]

CreatureType = Literal[
    "aberration",
    "beast",
    "celestial",
    "construct",
    "dragon",
    "elemental",
    "fey",
    "fiend",
    "giant",
    "humanoid",
    "monstrosity",
    "ooze",
    "plant",
    "undead",
]
TargetSide = Literal["enemy", "ally", "any"]
SummonControl = Literal["own_turn", "commanded"]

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
    """Base for all content models: unknown fields are errors and instances are immutable.

    Deep copies return the same object, so a copied game state shares its content defs instead of copying them. Never
    change a def's lists or dicts in place: build a new def with `model_copy(update=...)`.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    def __deepcopy__(self, memo: dict[int, object] | None = None) -> Self:
        return self
