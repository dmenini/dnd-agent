"""Turn plans that an LLM returns as structured output for an NPC's turn."""

from typing import Annotated, Final, Literal, Protocol, cast

from pydantic import BaseModel, ConfigDict, Field
from pydantic.config import JsonDict


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _require_kind(schema: JsonDict) -> None:
    required = cast("list[str]", schema.setdefault("required", []))
    if "kind" not in required:
        required.insert(0, "kind")


class _Step(_Model):
    """A plan step. `kind` has a Python default but is required in the JSON schema, so the LLM always sends it."""

    model_config = ConfigDict(extra="forbid", json_schema_extra=_require_kind)


class MoveStep(_Step):
    kind: Literal["move"] = Field(default="move", description="Step kind: move to a cell")
    cell: str = Field(description="Candidate id of the destination cell, such as P2")


class AttackStep(_Step):
    kind: Literal["attack"] = Field(default="attack", description="Step kind: attack a target")
    attack: str = Field(description="Attack id offered in the brief")
    target: str = Field(description="Creature id of the target, as listed in the brief")
    reckless: bool = Field(default=False, description="True to attack recklessly, if the brief offers it")


class UseStep(_Step):
    kind: Literal["use"] = Field(default="use", description="Step kind: use an action or item")
    action: str = Field(description="Action id offered in the brief")
    target: str = Field(description="Creature id of the target, as listed in the brief")


class CastStep(_Step):
    kind: Literal["cast"] = Field(default="cast", description="Step kind: cast a spell")
    spell: str = Field(description="Spell id offered in the brief")
    slot: int | None = Field(default=None, description="Spell slot level to spend, or null for a cantrip")
    targets: list[str] = Field(
        default_factory=list, description="Creature ids to target; empty for area, cell and self spells"
    )
    focus: str | None = Field(
        default=None,
        description="Area spell: creature id the blast should hit. Misty Step: candidate cell id, such as P2",
    )
    condition: str | None = Field(
        default=None, description="Condition id to remove, for a spell that cures one; otherwise null"
    )


class SimpleStep(_Step):
    kind: Literal["simple"] = Field(default="simple", description="Step kind: a simple action")
    type: Literal["dash", "disengage", "dodge", "hide", "stand_up"] = Field(description="Which simple action to take")
    cost: Literal["action", "bonus_action"] | None = Field(
        default=None,
        description='Dash, disengage and hide: "bonus_action" to use the bonus-action version the brief offers; '
        "otherwise null",
    )


class EndTurnStep(_Step):
    kind: Literal["end_turn"] = Field(default="end_turn", description="Step kind: end the turn")


PlanStep = Annotated[MoveStep | AttackStep | UseStep | CastStep | SimpleStep | EndTurnStep, Field(discriminator="kind")]


class TurnPlan(_Model):
    steps: list[PlanStep] = Field(description="Ordered steps to take this turn")
    narration: str = Field(description="One or two sentences describing what the creature does, for the log")
    intent: str = Field(default="", description="What the creature wants to do on its next turn")


class PlanReport(_Model):
    """A valid plan and how long the planner took to return it."""

    plan: TurnPlan
    latency_s: float


MAX_PLAN_STEPS: Final = 6
"""The controller ignores plan steps beyond this count."""


class Planner(Protocol):
    async def plan(self, brief: str) -> TurnPlan:
        """Return a plan for the rendered brief. Planners never see Python game objects."""
        ...


class PlannerError(RuntimeError):
    """A planner failed: network, throttling, or invalid output."""
