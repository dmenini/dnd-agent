"""Turn plans that an LLM returns as structured output for an NPC's turn."""

from typing import Annotated, Final, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MoveStep(_Model):
    kind: Literal["move"] = Field(default="move", description="Step kind: move to a cell")
    cell: str = Field(description="Candidate id of the destination cell, such as P2")


class AttackStep(_Model):
    kind: Literal["attack"] = Field(default="attack", description="Step kind: attack a target")
    attack: str = Field(description="Attack id offered in the brief")
    target: str = Field(description="Creature id of the target, as listed in the brief")


class UseStep(_Model):
    kind: Literal["use"] = Field(default="use", description="Step kind: use an action or item")
    action: str = Field(description="Action id offered in the brief")
    target: str = Field(description="Creature id of the target, as listed in the brief")


class SimpleStep(_Model):
    kind: Literal["simple"] = Field(default="simple", description="Step kind: a simple action")
    type: Literal["dash", "disengage", "dodge", "stand_up"] = Field(description="Which simple action to take")


class EndTurnStep(_Model):
    kind: Literal["end_turn"] = Field(default="end_turn", description="Step kind: end the turn")


PlanStep = Annotated[MoveStep | AttackStep | UseStep | SimpleStep | EndTurnStep, Field(discriminator="kind")]


class TurnPlan(_Model):
    steps: list[PlanStep] = Field(description="Ordered steps to take this turn")
    narration: str = Field(description="One or two sentences describing what the creature does, for the log")
    intent: str = Field(default="", description="Short tactical goal behind the steps")


MAX_PLAN_STEPS: Final = 6
"""The controller ignores plan steps beyond this count."""


class Planner(Protocol):
    async def plan(self, brief: str) -> TurnPlan:
        """Return a plan for the rendered brief. Planners never see Python game objects."""
        ...


class PlannerError(RuntimeError):
    """A planner failed: network, throttling, or invalid output."""
