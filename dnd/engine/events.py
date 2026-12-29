"""Events describing everything that happens in a game."""

from typing import Annotated, Final, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from dnd.content import Ability, Cell, DamageType, Skill
from dnd.engine.dice import D20Result

UNKNOWN: Final = "unknown"
"""Stands in for the id of a creature the receiving party does not know."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Contribution(_Model):
    source: str
    kind: Literal["add", "advantage", "disadvantage", "set", "auto_fail", "auto_crit"]
    value: int | None = None
    dice: list[int] = Field(default_factory=list)


class InitiativeEntry(_Model):
    actor: str
    roll: int
    total: int


class InitiativeRolled(_Model):
    type: Literal["initiative_rolled"] = "initiative_rolled"
    order: list[InitiativeEntry]


class TurnStarted(_Model):
    type: Literal["turn_started"] = "turn_started"
    actor: str
    round: int


class Moved(_Model):
    type: Literal["moved"] = "moved"
    actor: str
    path: list[Cell]
    feet: int


class Pushed(_Model):
    type: Literal["pushed"] = "pushed"
    actor: str
    by: str
    path: list[Cell]


class Teleported(_Model):
    type: Literal["teleported"] = "teleported"
    actor: str
    from_cell: Cell | None = Field(description="None when filtered for a party that did not see the start")
    to: Cell | None = Field(description="None when filtered for a party that did not see the end")


class SummonAppeared(_Model):
    type: Literal["summon_appeared"] = "summon_appeared"
    owner: str
    summon: str
    name: str = Field(description="Display name of the summon; it stays readable after the summon is gone")
    spell: str
    cell: Cell


SummonEndReason = Literal["expired", "concentration", "killed"]


class SummonEnded(_Model):
    type: Literal["summon_ended"] = "summon_ended"
    summon: str
    name: str = Field(description="Display name of the summon; a gone summon is not in the view")
    reason: SummonEndReason


class ActionTaken(_Model):
    type: Literal["action_taken"] = "action_taken"
    actor: str
    action: str


class SpellCast(_Model):
    type: Literal["spell_cast"] = "spell_cast"
    actor: str
    spell: str
    slot: int | None


class AttackRolled(_Model):
    type: Literal["attack_rolled"] = "attack_rolled"
    actor: str
    target: str
    attack: str
    d20: D20Result
    contributions: list[Contribution]
    total: int | None = Field(description="None when filtered for a party other than the attacker's")
    target_ac: int | None = Field(description="None when filtered for a party other than the target's")
    hit: bool
    crit: bool


SavePurpose = Literal["spell", "effect", "concentration", "repeat"]


class SavingThrowRolled(_Model):
    type: Literal["saving_throw_rolled"] = "saving_throw_rolled"
    actor: str
    ability: Ability
    dc: int
    d20: D20Result
    contributions: list[Contribution]
    total: int | None = Field(description="None when filtered for a party other than the creature's")
    success: bool
    purpose: SavePurpose


class AbilityCheckRolled(_Model):
    type: Literal["ability_check_rolled"] = "ability_check_rolled"
    actor: str
    ability: Ability
    skill: Skill | None
    d20: D20Result
    contributions: list[Contribution]
    total: int


class DamageDealt(_Model):
    type: Literal["damage_dealt"] = "damage_dealt"
    target: str
    source: str
    amount: int
    raw_amount: int | None = Field(description="None when filtered for a party other than the source's")
    damage_type: DamageType
    dice: list[int]
    contributions: list[Contribution]
    adjustment: Literal["none", "resisted", "vulnerable", "immune"]


class Healed(_Model):
    type: Literal["healed"] = "healed"
    target: str
    source: str
    amount: int = Field(description="Hit points actually gained, after the max HP cap")
    rolled: int | None = Field(description="Rolled healing before the cap; None for other parties than the target's")
    dice: list[int]


class ConditionAdded(_Model):
    type: Literal["condition_added"] = "condition_added"
    target: str
    condition: str


class ConditionRemoved(_Model):
    type: Literal["condition_removed"] = "condition_removed"
    target: str
    condition: str


ConcentrationReason = Literal["damage", "incapacitated", "new_spell", "expired", "dead", "no_targets"]


class ConcentrationEnded(_Model):
    type: Literal["concentration_ended"] = "concentration_ended"
    actor: str
    spell: str
    reason: ConcentrationReason


class ResourceSpent(_Model):
    type: Literal["resource_spent"] = "resource_spent"
    actor: str
    resource: str
    remaining: int


class ReactionOffered(_Model):
    type: Literal["reaction_offered"] = "reaction_offered"
    actor: str
    trigger: Literal["opportunity_attack"]
    against: str


class CreatureDowned(_Model):
    type: Literal["creature_downed"] = "creature_downed"
    target: str
    dead: bool


class DeathSaveRolled(_Model):
    type: Literal["death_save_rolled"] = "death_save_rolled"
    actor: str
    roll: int
    successes: int
    failures: int
    outcome: Literal["continue", "stable", "dead", "revived"]


class TurnEnded(_Model):
    type: Literal["turn_ended"] = "turn_ended"
    actor: str


EncounterResult = Literal["victory", "disengaged"]


def check_winner(result: EncounterResult, winner: str | None) -> None:
    """A victory has a winner; a disengaged end has none."""
    if (winner is None) != (result == "disengaged"):
        msg = f"a {result} end {'has no' if result == 'disengaged' else 'needs a'} winner"
        raise ValueError(msg)


class EncounterEnded(_Model):
    type: Literal["encounter_ended"] = "encounter_ended"
    result: EncounterResult = "victory"
    winner: str | None
    round: int

    @model_validator(mode="after")
    def _winner_matches_result(self) -> Self:
        check_winner(self.result, self.winner)
        return self


Event = Annotated[
    InitiativeRolled
    | TurnStarted
    | Moved
    | Pushed
    | Teleported
    | SummonAppeared
    | SummonEnded
    | ActionTaken
    | SpellCast
    | AttackRolled
    | SavingThrowRolled
    | AbilityCheckRolled
    | DamageDealt
    | Healed
    | ConditionAdded
    | ConditionRemoved
    | ConcentrationEnded
    | ResourceSpent
    | ReactionOffered
    | CreatureDowned
    | DeathSaveRolled
    | TurnEnded
    | EncounterEnded,
    Field(discriminator="type"),
]
