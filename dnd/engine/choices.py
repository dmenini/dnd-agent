"""Options offered to players and the choices they submit."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from dnd.content import Cell

SimpleType = Literal["dash", "disengage", "dodge", "stand_up", "end_turn", "decline"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MoveOption(_Model):
    type: Literal["move"] = "move"
    label: str
    reachable: dict[str, int]


class AttackOption(_Model):
    type: Literal["attack"] = "attack"
    label: str
    attack: str
    targets: list[str]


class UseOption(_Model):
    type: Literal["use"] = "use"
    label: str
    action: str
    targets: list[str]


class SimpleOption(_Model):
    type: SimpleType
    label: str


class OpportunityAttackOption(_Model):
    type: Literal["opportunity_attack"] = "opportunity_attack"
    label: str
    attack: str
    target: str


Option = Annotated[
    MoveOption | AttackOption | UseOption | SimpleOption | OpportunityAttackOption,
    Field(discriminator="type"),
]


class MoveChoice(_Model):
    type: Literal["move"] = "move"
    to: Cell
    via: list[Cell] = Field(default_factory=list)


class AttackChoice(_Model):
    type: Literal["attack"] = "attack"
    attack: str
    target: str


class UseChoice(_Model):
    type: Literal["use"] = "use"
    action: str
    target: str


class SimpleChoice(_Model):
    type: SimpleType


class OpportunityAttackChoice(_Model):
    type: Literal["opportunity_attack"] = "opportunity_attack"
    attack: str
    target: str


Choice = Annotated[
    MoveChoice | AttackChoice | UseChoice | SimpleChoice | OpportunityAttackChoice,
    Field(discriminator="type"),
]


class PendingChoice(_Model):
    actor: str
    kind: Literal["turn", "reaction"]
    options: list[Option]


class IllegalChoice(ValueError):  # noqa: N818
    """Raised when a submitted choice is not among the pending options."""
