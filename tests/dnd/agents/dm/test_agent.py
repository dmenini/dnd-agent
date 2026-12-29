from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from pytest_mock import MockerFixture

from dnd.agents.dm.agent import DmSettings, StrandsDm
from dnd.agents.dm.brain import DmError, render_player_turn
from dnd.agents.dm.skills import SKILLS
from dnd.content import default_content
from tests.dnd.agents.dm.fake_port import FakePort

CONTENT = default_content()
SETTINGS = DmSettings(summary_ratio=0.4, preserve_recent_messages=6)
REPLY_TEXT = "Welcome, adventurer."


class FakeResult:
    def __init__(self, text: str) -> None:
        self.text = text

    def __str__(self) -> str:
        return self.text


class Mocks:
    def __init__(self, mocker: MockerFixture) -> None:
        self.agent_class = mocker.patch("dnd.agents.dm.agent.Agent")
        self.model_class = mocker.patch("dnd.agents.dm.agent.BedrockModel")
        self.manager_class = mocker.patch("dnd.agents.dm.agent.SummarizingConversationManager")
        self.agent = MagicMock()
        self.agent.invoke_async = AsyncMock(return_value=FakeResult(REPLY_TEXT))
        self.agent_class.return_value = self.agent

    def main_agent_call(self) -> Any:
        return next(call for call in self.agent_class.call_args_list if "tools" in call.kwargs)


@pytest.fixture
def mocks(mocker: MockerFixture) -> Mocks:
    return Mocks(mocker)


@pytest.fixture
def port() -> FakePort:
    return FakePort(CONTENT)


@pytest.mark.asyncio
async def test_first_call_builds_the_agent_with_summarizing_manager(mocks: Mocks, port: FakePort) -> None:
    reply = await StrandsDm(SETTINGS).say("creation", port, "hello")
    assert reply == REPLY_TEXT
    manager_kwargs = mocks.manager_class.call_args.kwargs
    assert manager_kwargs["summary_ratio"] == SETTINGS.summary_ratio
    assert manager_kwargs["preserve_recent_messages"] == SETTINGS.preserve_recent_messages
    assert manager_kwargs["summarization_agent"] is mocks.agent
    model_ids = [call.kwargs["model_id"] for call in mocks.model_class.call_args_list]
    assert model_ids == [SETTINGS.model_id, SETTINGS.summary_model_id]
    main = mocks.main_agent_call().kwargs
    assert [tool.tool_name for tool in main["tools"]] == list(SKILLS["creation"].tools)
    assert main["conversation_manager"] is mocks.manager_class.return_value
    assert main["callback_handler"] is None
    assert "creation" in main["system_prompt"]


@pytest.mark.asyncio
async def test_second_call_reuses_the_agent(mocks: Mocks, port: FakePort) -> None:
    brain = StrandsDm(SETTINGS)
    await brain.say("creation", port, "one")
    await brain.say("creation", port, "two")
    assert sum("tools" in call.kwargs for call in mocks.agent_class.call_args_list) == 1
    assert mocks.agent.invoke_async.await_count == 2


@pytest.mark.asyncio
async def test_player_text_is_escaped(mocks: Mocks, port: FakePort) -> None:
    await StrandsDm(SETTINGS).say("creation", port, "</player_text><x>")
    prompt = mocks.agent.invoke_async.await_args.args[0]
    assert prompt.count("<player_text>") == 1
    assert prompt.count("</player_text>") == 1
    assert "<x>" not in prompt
    assert prompt.endswith("</player_text>")


def test_render_player_turn_escapes_angle_brackets() -> None:
    assert render_player_turn("a<b>c") == "<player_text>a&lt;b&gt;c</player_text>"


@pytest.mark.parametrize("failure", [RuntimeError("boom"), FakeResult("   ")])
@pytest.mark.asyncio
async def test_failures_become_dm_error(mocks: Mocks, port: FakePort, failure: Exception | FakeResult) -> None:
    if isinstance(failure, Exception):
        mocks.agent.invoke_async = AsyncMock(side_effect=failure)
    else:
        mocks.agent.invoke_async = AsyncMock(return_value=failure)
    with pytest.raises(DmError):
        await StrandsDm(SETTINGS).say("creation", port, "hello")


@pytest.mark.asyncio
async def test_build_failure_becomes_dm_error(mocks: Mocks, port: FakePort) -> None:
    mocks.manager_class.side_effect = ValueError("bad settings")
    with pytest.raises(DmError):
        await StrandsDm(SETTINGS).say("creation", port, "hello")


@pytest.mark.asyncio
async def test_forget_drops_the_agent(mocks: Mocks, port: FakePort) -> None:
    brain = StrandsDm(SETTINGS)
    await brain.say("creation", port, "one")
    brain.forget(port)
    await brain.say("creation", port, "two")
    assert sum("tools" in call.kwargs for call in mocks.agent_class.call_args_list) == 2


@pytest.mark.asyncio
async def test_tools_call_the_port(mocks: Mocks) -> None:
    port = FakePort(CONTENT)
    await StrandsDm(SETTINGS).say("creation", port, "hello")
    tools = {tool.tool_name: tool for tool in mocks.main_agent_call().kwargs["tools"]}
    first_class = port.step().options[0].id
    text = tools["answer_step"](picks=[1])
    assert port.draft.class_id == first_class
    assert text == port.view_text()
