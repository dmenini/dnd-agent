"""Production planner: Claude on AWS Bedrock through Strands Agents. The only module that imports `strands`."""

from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel
from strands import Agent
from strands.models import BedrockModel

from dnd.agents.plan import MAX_PLAN_STEPS, PlannerError, TurnPlan

SYSTEM_PROMPT_PATH = Path(__file__).parent / "prompts" / "npc_system.md"


class NpcLlmSettings(BaseModel):
    model_id: str = "eu.anthropic.claude-sonnet-5-5"
    region: str = "eu-central-1"
    effort: Literal["low", "medium", "high"] | None = "low"
    max_tokens: int = 4000


class StrandsPlanner:
    """Plans one NPC turn per call with a fresh agent, so no conversation history grows."""

    def __init__(self, settings: NpcLlmSettings | None = None) -> None:
        self._settings = settings if settings is not None else NpcLlmSettings()
        self._system_prompt = SYSTEM_PROMPT_PATH.read_text(encoding="utf-8").replace("{max_steps}", str(MAX_PLAN_STEPS))
        extra_fields: dict[str, Any] = {}
        if self._settings.effort is not None:
            extra_fields["output_config"] = {"effort": self._settings.effort}
        # Built once: configuration errors fail at wiring time, and the boto client is reused across turns.
        self._model = BedrockModel(
            model_id=self._settings.model_id,
            region_name=self._settings.region,
            max_tokens=self._settings.max_tokens,
            additional_request_fields=extra_fields or None,
        )

    async def plan(self, brief: str) -> TurnPlan:
        try:
            agent = Agent(model=self._model, system_prompt=self._system_prompt, callback_handler=None)
            result = await agent.invoke_async(brief, structured_output_model=TurnPlan)
        except Exception as exc:  # single boundary to an external service: wrap everything
            msg = f"planner call failed: {exc!r}"
            raise PlannerError(msg) from exc
        plan = result.structured_output
        if not isinstance(plan, TurnPlan):
            msg = "planner returned no structured output"
            raise PlannerError(msg)
        return plan
