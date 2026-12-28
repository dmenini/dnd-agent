"""Options offered to players and the choices they submit."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from dnd.content import ActionCost, Cell

MAX_WAYPOINTS = 10

SimpleType = Literal["dash", "disengage", "dodge", "stand_up", "end_turn", "decline"]
OptionCost = Literal[ActionCost, "movement"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AttackMode(_Model):
    attack: str
    target: str
    mode: Literal["advantage", "disadvantage"]


class CellTactics(_Model):
    provokes: list[str] = Field(default_factory=list)
    attack_modes: list[AttackMode] = Field(default_factory=list)


class MoveOption(_Model):
    type: Literal["move"] = "move"
    label: str
    cost: OptionCost = "movement"
    reachable: dict[str, int]
    tactics: dict[str, CellTactics] = Field(default_factory=dict)  # "x,y" key; only cells with non-empty tactics


class AttackOption(_Model):
    type: Literal["attack"] = "attack"
    label: str
    cost: OptionCost = "action"
    attack: str
    targets: list[str]
    modes: dict[str, Literal["advantage", "disadvantage"]] = Field(default_factory=dict)


class UseOption(_Model):
    type: Literal["use"] = "use"
    label: str
    cost: OptionCost
    action: str
    targets: list[str]


class CastOption(_Model):
    type: Literal["cast"] = "cast"
    label: str
    cost: OptionCost
    spell: str
    level: int
    slots: list[int] = Field(default_factory=list)  # castable slot levels; empty for cantrips
    target: Literal["self", "creature", "creatures", "area", "cell"]
    targets: list[str] = Field(default_factory=list)
    count: dict[int, int] = Field(default_factory=dict)  # slot level (0 for cantrips) -> targets to pick
    shape: str | None = None
    size_ft: int | None = None
    range_ft: int


class SimpleOption(_Model):
    type: SimpleType
    label: str
    cost: OptionCost


class OpportunityAttackOption(_Model):
    type: Literal["opportunity_attack"] = "opportunity_attack"
    label: str
    cost: OptionCost = "reaction"
    attack: str
    target: str


Option = Annotated[
    MoveOption | AttackOption | UseOption | CastOption | SimpleOption | OpportunityAttackOption,
    Field(discriminator="type"),
]


class MoveChoice(_Model):
    type: Literal["move"] = "move"
    to: Cell
    via: list[Cell] = Field(default_factory=list, max_length=MAX_WAYPOINTS)


class AttackChoice(_Model):
    type: Literal["attack"] = "attack"
    attack: str
    target: str


class UseChoice(_Model):
    type: Literal["use"] = "use"
    action: str
    target: str


class CastChoice(_Model):
    type: Literal["cast"] = "cast"
    spell: str
    slot: int | None = None
    targets: list[str] = Field(default_factory=list)


class SimpleChoice(_Model):
    type: SimpleType


class OpportunityAttackChoice(_Model):
    type: Literal["opportunity_attack"] = "opportunity_attack"
    attack: str
    target: str


Choice = Annotated[
    MoveChoice | AttackChoice | UseChoice | CastChoice | SimpleChoice | OpportunityAttackChoice,
    Field(discriminator="type"),
]


class PendingChoice(_Model):
    actor: str
    kind: Literal["turn", "reaction"]
    options: list[Option]


class IllegalChoice(ValueError):  # noqa: N818
    """Raised when a submitted choice is not among the pending options."""
