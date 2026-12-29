"""The Strands DM agent: one agent per session, kept across turns, structured by tools."""

import functools
import inspect
from collections.abc import Callable
from typing import Any, Literal

from pydantic import BaseModel
from strands import Agent, tool
from strands.agent.conversation_manager import SummarizingConversationManager
from strands.models import BedrockModel

from dnd.agents.dm.brain import DmError, render_player_turn
from dnd.agents.dm.creation_tools import CREATION_TOOLS, CreationPort
from dnd.agents.dm.skills import SKILLS, system_prompt

# `proactive_compression` and `pin_first` are left off. Proactive compression needs the context window of the
# model, which Bedrock does not report here, and the overflow path already summarizes. The system prompt carries the
# instructions, so the first message is not worth pinning.


class DmSettings(BaseModel):
    model_id: str = "eu.anthropic.claude-sonnet-5-5"
    region: str = "eu-central-1"
    effort: Literal["low", "medium", "high"] | None = "low"
    max_tokens: int = 1500
    summary_model_id: str = "eu.anthropic.claude-haiku-5-5"
    summary_ratio: float = 0.3
    preserve_recent_messages: int = 10


def _bind_tool(function: Callable[..., str], port: CreationPort) -> Any:
    """A Strands tool that calls `function(port, ...)`. The model sees the signature without `port`."""

    @functools.wraps(function)
    def bound(*args: Any, **kwargs: Any) -> str:
        return function(port, *args, **kwargs)

    signature = inspect.signature(function)
    bound.__signature__ = signature.replace(parameters=list(signature.parameters.values())[1:])  # type: ignore[attr-defined]
    bound.__annotations__ = {name: kind for name, kind in function.__annotations__.items() if name != "port"}
    return tool(bound)


class StrandsDm:
    """Implements `DmBrain`. The session passes its port; the agent of that port is built on the first call."""

    def __init__(self, settings: DmSettings | None = None) -> None:
        self._settings = settings if settings is not None else DmSettings()
        extra_fields: dict[str, Any] = {}
        if self._settings.effort is not None:
            extra_fields["output_config"] = {"effort": self._settings.effort}
        self._model = BedrockModel(
            model_id=self._settings.model_id,
            region_name=self._settings.region,
            max_tokens=self._settings.max_tokens,
            additional_request_fields=extra_fields or None,
        )
        self._summary_model = BedrockModel(
            model_id=self._settings.summary_model_id,
            region_name=self._settings.region,
            max_tokens=self._settings.max_tokens,
        )
        self._agents: dict[int, tuple[str, Agent]] = {}

    def _build(self, skill: str, port: CreationPort) -> Agent:
        summarizer = Agent(model=self._summary_model, callback_handler=None)
        manager = SummarizingConversationManager(
            summary_ratio=self._settings.summary_ratio,
            preserve_recent_messages=self._settings.preserve_recent_messages,
            summarization_agent=summarizer,
        )
        return Agent(
            model=self._model,
            system_prompt=system_prompt(skill),
            tools=[_bind_tool(CREATION_TOOLS[name], port) for name in SKILLS[skill].tools],
            conversation_manager=manager,
            callback_handler=None,
        )

    def _agent_for(self, skill: str, port: CreationPort) -> Agent:
        known = self._agents.get(id(port))
        if known is not None and known[0] == skill:
            return known[1]
        agent = self._build(skill, port)
        self._agents[id(port)] = (skill, agent)
        return agent

    async def say(self, skill: str, port: CreationPort, text: str) -> str:
        try:
            agent = self._agent_for(skill, port)
            result = await agent.invoke_async(render_player_turn(text))
        except Exception as exc:  # single boundary to an external service: wrap everything
            msg = f"dm call failed: {exc!r}"
            raise DmError(msg) from exc
        reply = str(result).strip()
        if not reply:
            raise DmError("dm returned an empty reply")
        return reply

    def forget(self, port: CreationPort) -> None:
        self._agents.pop(id(port), None)
