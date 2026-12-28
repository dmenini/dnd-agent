"""Rules modify engine queries (armor class, rolls, speed)."""

from typing import Literal, Self

from pydantic import Field, model_validator

from dnd.content.expressions import DICE_TERM
from dnd.content.schema.common import Ability, ContentModel, DamageType, Expr, Skill
from dnd.content.schema.predicates import Predicate

QueryKind = Literal[
    "armor_class",
    "attack_roll",
    "damage_roll",
    "crit_threshold",
    "saving_throw",
    "ability_check",
    "speed",
    "sculpt_count",
    "healing",
    "damage_taken",
]

ROLL_KINDS: frozenset[str] = frozenset({"attack_roll", "damage_roll", "saving_throw", "ability_check"})
_NOT_FOR_DAMAGE_TAKEN = ("ability", "skill", "add", "advantage", "disadvantage", "set", "auto_fail", "auto_crit")


class Rule(ContentModel):
    affects: QueryKind = Field(description="Which query this rule modifies")
    scope: Literal["self", "incoming"] = Field(
        default="self",
        description="`self`: the owner is the query's actor. `incoming`: the owner is the query's target",
    )
    when: Predicate | None = Field(default=None, description="Predicate evaluated against the query's actor and target")
    ability: Ability | None = Field(
        default=None, description="For saving_throw and ability_check: restrict to this ability"
    )
    skill: Skill | None = Field(default=None, description="For ability_check only: restrict to this skill")
    add: Expr | None = Field(default=None, description="Value added to the result")
    advantage: bool = Field(default=False, description="Grants advantage")
    disadvantage: bool = Field(default=False, description="Imposes disadvantage")
    set: int | None = Field(default=None, description="Overrides the result with this value")
    auto_fail: bool = Field(default=False, description="Automatically fails (saving throws)")
    auto_crit: bool = Field(default=False, description="Hits are automatic critical hits")
    resist: list[DamageType] = Field(default=[], description="For damage_taken only: damage types halved")
    immune: list[DamageType] = Field(default=[], description="For damage_taken only: damage types ignored")
    vulnerable: list[DamageType] = Field(default=[], description="For damage_taken only: damage types doubled")

    @model_validator(mode="after")
    def _dice_only_in_rolls(self) -> Self:
        if self.add is not None and DICE_TERM.search(str(self.add)) and self.affects not in ROLL_KINDS:
            msg = f"a dice term in `add` is allowed only for rolls and saves, not {self.affects}"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _skill_only_in_ability_checks(self) -> Self:
        if self.skill is not None and self.affects != "ability_check":
            msg = f"skill is allowed only for ability_check, not {self.affects}"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _damage_types_only_in_damage_taken(self) -> Self:
        if (self.resist or self.immune or self.vulnerable) and self.affects != "damage_taken":
            msg = f"resist, immune and vulnerable are allowed only for damage_taken, not {self.affects}"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _damage_taken_has_only_damage_types(self) -> Self:
        if self.affects != "damage_taken":
            return self
        # Compare by identity: `set: 0` is set, but 0 == False.
        extra = [
            name
            for name in _NOT_FOR_DAMAGE_TAKEN
            if getattr(self, name) is not None and getattr(self, name) is not False
        ]
        if extra:
            msg = f"damage_taken allows only resist, immune, vulnerable and when, not {', '.join(extra)}"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _no_incoming_damage_taken(self) -> Self:
        if self.scope == "incoming" and self.affects == "damage_taken":
            msg = "scope incoming is not allowed for damage_taken: use scope self, the owner takes the damage"
            raise ValueError(msg)
        return self
