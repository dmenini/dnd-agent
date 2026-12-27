"""Options offered to players and the choices they submit."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from dnd.content import Cell

MAX_WAYPOINTS = 10

SimpleType = Literal["dash", "disengage", "dodge", "stand_up", "end_turn", "decline"]
OptionCost = Literal["action", "bonus_action", "reaction", "movement", "free"]
SIMPLE_COSTS: dict[str, OptionCost] = {
    "dash": "action",
    "disengage": "action",
    "dodge": "action",
    "stand_up": "movement",
    "end_turn": "free",
    "decline": "free",
}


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


class SimpleOption(_Model):
    type: SimpleType
    label: str
    cost: OptionCost = "free"  # replaced by SIMPLE_COSTS[type] when missing

    @model_validator(mode="before")
    @classmethod
    def _default_cost(cls, data: Any) -> Any:
        if isinstance(data, dict) and "cost" not in data and data.get("type") in SIMPLE_COSTS:
            return {**data, "cost": SIMPLE_COSTS[data["type"]]}
        return data


class OpportunityAttackOption(_Model):
    type: Literal["opportunity_attack"] = "opportunity_attack"
    label: str
    cost: OptionCost = "reaction"
    attack: str
    target: str


Option = Annotated[
    MoveOption | AttackOption | UseOption | SimpleOption | OpportunityAttackOption,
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
