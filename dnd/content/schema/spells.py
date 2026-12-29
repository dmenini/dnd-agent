"""Spells."""

import re
from typing import Annotated, Literal, Self

from pydantic import Field, field_validator, model_validator

from dnd.content.schema.common import (
    Ability,
    AreaShape,
    AttackKind,
    ContentModel,
    CreatureType,
    DamageType,
    Expr,
    SpellSchool,
    TargetSide,
)
from dnd.content.schema.effects import ActionCost, Effect, summon_effects
from dnd.content.schema.rules import Rule

SINGLE_DICE_TERM = re.compile(r"\d+d\d+")


class SelfTarget(ContentModel):
    type: Literal["self"] = Field(description="The caster")


class ChosenTarget(ContentModel):
    side: TargetSide = Field(default="enemy", description="Which creatures can be chosen: enemies, allies or any")
    creature_types: list[CreatureType] = Field(default=[], description="Allowed creature types (empty means any)")


class CreatureTarget(ChosenTarget):
    type: Literal["creature"] = Field(description="One creature")


class CreaturesTarget(ChosenTarget):
    type: Literal["creatures"] = Field(description="Several creatures")
    count: int = Field(description="Number of creatures")
    repeat: bool = Field(default=True, description="False: each creature can be chosen only once, up to `count`")


class AreaTarget(ContentModel):
    type: Literal["area"] = Field(description="An area")
    shape: AreaShape = Field(description="Area shape")
    size_ft: int = Field(description="Area size in feet")
    origin: Literal["self", "point"] = Field(description="Starts at the caster or at a chosen point")


class CellTarget(ContentModel):
    type: Literal["cell"] = Field(description="One grid cell")


SpellTarget = Annotated[
    SelfTarget | CreatureTarget | CreaturesTarget | AreaTarget | CellTarget,
    Field(discriminator="type"),
]


class SpellSave(ContentModel):
    ability: Ability = Field(description="Save ability")
    half_on_success: bool = Field(default=True, description="Damage is halved on a successful save")


class SpellDamage(ContentModel):
    amount: Expr = Field(description="Damage expression")
    damage_type: DamageType = Field(description="Damage type")


class Upcast(ContentModel):
    damage: str | None = Field(default=None, description="Extra damage dice per slot level above the spell level")
    heal: str | None = Field(default=None, description="Extra healing dice per slot level above the spell level")
    count: int = Field(default=0, description="Extra targets per slot level above the spell level")

    @field_validator("damage", "heal")
    @classmethod
    def _one_dice_term(cls, dice: str | None) -> str | None:
        if dice is not None and not SINGLE_DICE_TERM.fullmatch(dice):
            msg = "upcast dice must be one dice term such as 1d6"
            raise ValueError(msg)
        return dice


class SpellDef(ContentModel):
    id: str = Field(description="Spell id")
    name: str = Field(description="Display name")
    description: str = Field(description="Rules text")
    level: int = Field(ge=0, le=9, description="Spell level, 0 for a cantrip")
    school: SpellSchool = Field(description="School of magic")
    cost: ActionCost = Field(description="Action economy cost")
    range_ft: int = Field(description="Range in feet")
    target: SpellTarget = Field(description="What the spell targets")
    attack: AttackKind | None = Field(default=None, description="Spell attack roll kind")
    save: SpellSave | None = Field(default=None, description="Saving throw against the spell")
    damage: SpellDamage | None = Field(default=None, description="Damage dealt")
    heal: Expr | None = Field(default=None, description="Hit points restored to each target")
    effects: list[Effect] = Field(
        default=[], description="Effects on a hit (attack), on a failed save (save) or always (auto)"
    )
    rules: list[Rule] = Field(default=[], description="Rules that apply while the spell is cast")
    concentration: bool = Field(default=False, description="The caster must concentrate; one spell at a time")
    cantrip_scaling: dict[int, Expr] = Field(default={}, description="Caster level to damage expression (cantrips)")
    upcast: Upcast | None = Field(default=None, description="Gains when cast with a higher slot")

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        problems = []
        if self.attack and self.save:
            problems.append("a spell cannot have both attack and save")
        if self.attack and not isinstance(self.target, CreatureTarget | CreaturesTarget):
            problems.append("attack needs a creature or creatures target")
        if self.cantrip_scaling and self.level != 0:
            problems.append("cantrip_scaling is only for cantrips")
        if self.upcast and self.level < 1:
            problems.append("upcast is only for leveled spells")
        if isinstance(self.target, CellTarget | SelfTarget) and (self.attack or self.save):
            problems.append("cell and self targets have no attack or save")
        if self.heal is not None and (
            self.attack
            or self.save
            or not isinstance(self.target, CreatureTarget | CreaturesTarget)
            or self.target.side == "enemy"
        ):
            problems.append("heal needs an ally or any creature target and no attack or save")
        summons = any(True for _ in summon_effects(self.effects))
        concentration_targets = SelfTarget | CreatureTarget | CreaturesTarget | CellTarget
        if self.concentration and not isinstance(self.target, concentration_targets):
            problems.append("concentration needs a self, creature, creatures or cell target")
        if self.concentration and isinstance(self.target, CellTarget) and not summons:
            problems.append("concentration needs a summon effect on a cell target")
        if problems:
            raise ValueError("; ".join(problems))
        return self
