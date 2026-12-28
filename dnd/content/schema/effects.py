"""Effects, actions and monster attacks."""

from collections.abc import Iterator
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from dnd.content.schema.common import Ability, AttackKind, Boundary, ContentModel, DamageType, Expr
from dnd.content.schema.predicates import Predicate

ActionCost = Literal["action", "bonus_action", "reaction", "free"]


class DamageEffect(ContentModel):
    type: Literal["damage"] = Field(description="Deals damage")
    amount: Expr = Field(description="Damage expression")
    damage_type: DamageType | Literal["weapon"] = Field(
        description="Damage type; `weapon` takes the type of the hook's attack (attack-hook triggers only)"
    )


class HealEffect(ContentModel):
    type: Literal["heal"] = Field(description="Restores hit points")
    amount: Expr = Field(description="Healing expression")


class SplitHealEffect(ContentModel):
    type: Literal["split_heal"] = Field(description="Splits a pool of healing among the user's party within range")
    amount: Expr = Field(description="Healing pool expression")
    range_ft: int = Field(description="Range in feet from the user")
    cap_fraction: float = Field(default=0.5, description="No ally is healed above this fraction of its maximum HP")


class TurnUntil(ContentModel):
    type: Literal["turn"] = Field(description="Ends at a turn boundary")
    boundary: Boundary = Field(description="Start or end of the turn")
    of: Literal["caster", "target"] = Field(description="Whose next turn it is")


class RoundsUntil(ContentModel):
    type: Literal["rounds"] = Field(description="Ends after a number of rounds, at the caster's turn start")
    rounds: int = Field(ge=1, description="Number of rounds")


class NeverUntil(ContentModel):
    type: Literal["never"] = Field(description="Never ends on its own")


Until = Annotated[TurnUntil | RoundsUntil | NeverUntil, Field(discriminator="type")]


class RepeatSave(ContentModel):
    ability: Ability = Field(description="Ability of the repeated save")
    boundary: Boundary = Field(default="end", description="Roll at the start or end of the bearer's turn")


class ApplyConditionEffect(ContentModel):
    type: Literal["apply_condition"] = Field(description="Applies a condition")
    condition: str = Field(description="Condition id")
    until: Until = Field(default=NeverUntil(type="never"), description="When the condition ends")
    repeat_save: RepeatSave | None = Field(
        default=None, description="The bearer repeats this save to end the condition"
    )


class RemoveConditionEffect(ContentModel):
    type: Literal["remove_condition"] = Field(description="Removes every instance of the listed conditions")
    conditions: list[str] = Field(description="Condition ids")


class GrantActionEffect(ContentModel):
    type: Literal["grant_action"] = Field(description="Grants one extra action this turn")


class PushEffect(ContentModel):
    type: Literal["push"] = Field(description="Pushes the target away from the actor")
    distance_ft: int = Field(description="Push distance in feet")


class TeleportEffect(ContentModel):
    type: Literal["teleport"] = Field(description="Moves the actor to the chosen cell")


class SaveEffect(ContentModel):
    type: Literal["save"] = Field(description="Target makes a saving throw")
    ability: Ability = Field(description="Save ability")
    dc: Expr = Field(description="Difficulty class")
    on_failure: list["Effect"] = Field(description="Effects on a failed save")
    on_success: list["Effect"] = Field(default=[], description="Effects on a successful save")


class SummonEffect(ContentModel):
    type: Literal["summon"] = Field(description="Summons creatures from a monster stat block")
    monster: str = Field(description="Monster id of the stat block")
    count: int = Field(default=1, ge=1, description="Number of creatures summoned")
    control: Literal["own_turn", "commanded"] = Field(
        description="`own_turn`: the summon takes its own turn. `commanded`: the owner spends actions to command it"
    )
    until: Until = Field(description="When the summons vanish")
    attack_bonus: Expr | None = Field(default=None, description="Overrides the to-hit of the summon's attacks")
    damage: Expr | None = Field(default=None, description="Overrides the damage of the summon's attacks")
    targetable: bool = Field(default=True, description="Enemies may target the summons")
    sees: bool = Field(default=True, description="The summons share sight with the owner's party")
    blocks: bool = Field(default=True, description="The summons block movement")
    can_attack: bool = Field(default=True, description="The summons can attack")
    command_on_cast: bool = Field(
        default=False,
        description="A commanded summon: the cast is the turn's first command, so the summons can act at once",
    )


Effect = Annotated[
    DamageEffect
    | HealEffect
    | SplitHealEffect
    | ApplyConditionEffect
    | RemoveConditionEffect
    | GrantActionEffect
    | PushEffect
    | TeleportEffect
    | SaveEffect
    | SummonEffect,
    Field(discriminator="type"),
]

SaveEffect.model_rebuild()


class ActionDef(ContentModel):
    id: str = Field(description="Action id")
    name: str = Field(description="Display name")
    description: str = Field(description="Rules text")
    cost: ActionCost = Field(description="Action economy cost")
    uses: str | None = Field(default=None, description="Resource id spent on use")
    target: Literal["self", "self_or_adjacent"] = Field(description="Who can be targeted")
    when: Predicate | None = Field(
        default=None, description="Predicate evaluated with the user as actor; the action is offered only while true"
    )
    effects: list[Effect] = Field(description="Effects applied on use")


class AttackDef(ContentModel):
    id: str = Field(description="Attack id")
    name: str = Field(description="Display name")
    kind: AttackKind = Field(description="Melee or ranged")
    to_hit: int = Field(description="Attack bonus")
    reach_ft: int = Field(default=5, description="Reach in feet (melee)")
    normal_range_ft: int | None = Field(default=None, description="Normal range in feet (ranged)")
    long_range_ft: int | None = Field(default=None, description="Long range in feet (ranged)")
    damage: Expr = Field(description="Damage expression")
    damage_type: DamageType = Field(description="Damage type")
    on_hit: list[Effect] = Field(default=[], description="Extra effects on a hit")

    @model_validator(mode="after")
    def _ranged_needs_ranges(self) -> Self:
        if self.kind == "ranged" and (self.normal_range_ft is None or self.long_range_ft is None):
            msg = "ranged attacks require normal_range_ft and long_range_ft"
            raise ValueError(msg)
        return self


def summon_effects(effects: list[Effect]) -> Iterator[SummonEffect]:
    """Yield every summon effect in `effects`, including those nested in save outcomes."""
    for effect in effects:
        if isinstance(effect, SummonEffect):
            yield effect
        elif isinstance(effect, SaveEffect):
            yield from summon_effects(effect.on_failure)
            yield from summon_effects(effect.on_success)
