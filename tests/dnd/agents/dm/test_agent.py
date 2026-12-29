import warnings
from typing import Any

import pytest
from pytest_mock import MockerFixture
from strands import Agent
from strands.models import BedrockModel

from dnd.agents.dm.agent import DmSettings, StrandsDm, _bind_tool
from dnd.agents.dm.brain import DmError, render_player_turn
from dnd.agents.dm.creation_tools import CREATION_TOOLS
from dnd.agents.dm.skills import SKILLS
from dnd.content import default_content
from tests.dnd.agents.dm.fake_port import FakePort

CONTENT = default_content()
SETTINGS = DmSettings(summarize_at="60%", preserve_recent_messages=6)
REPLY_TEXT = "Welcome, adventurer."


@pytest.fixture
def port() -> FakePort:
    return FakePort(CONTENT)


@pytest.fixture
def models(mocker: MockerFixture) -> list[Any]:
    """The main model, then the summary model, in the order the agent builds them."""
    built = [mocker.sentinel.main_model, mocker.sentinel.summary_model]
    mocker.patch("dnd.agents.dm.agent.build_bedrock_model", side_effect=built)
    return built


@pytest.fixture
def agents(mocker: MockerFixture, models: list[Any]) -> list[Any]:
    """Every agent the code builds; each is its own mock, so a test can tell them apart."""
    built: list[Any] = []

    def make_agent(**kwargs: Any) -> Any:
        agent = mocker.MagicMock()
        agent.kwargs = kwargs
        agent.invoke_async = mocker.AsyncMock(return_value=REPLY_TEXT)
        built.append(agent)
        return agent

    mocker.patch("dnd.agents.dm.agent.Agent", side_effect=make_agent)
    return built


@pytest.fixture
def offload(mocker: MockerFixture) -> Any:
    return mocker.patch("dnd.agents.dm.agent.Offload")


@pytest.fixture
def context_manager_class(mocker: MockerFixture) -> Any:
    return mocker.patch("dnd.agents.dm.agent.ContextManager")


@pytest.mark.asyncio
async def test_first_call_builds_one_agent_that_summarizes_with_haiku(
    agents: list[Any], offload: Any, context_manager_class: Any, port: FakePort, mocker: MockerFixture
) -> None:
    reply = await StrandsDm(SETTINGS).say("creation", port, "hello")
    assert reply == REPLY_TEXT
    offload.summarize.assert_called_once_with("*", {"model": mocker.sentinel.summary_model})
    summarize = offload.summarize.return_value
    summarize.when.assert_called_once_with(context_utilization="60%", preserve_recent=6)
    context_manager_class.assert_called_once_with(strategies=[summarize.when.return_value])
    (main,) = agents
    assert main.kwargs["model"] is mocker.sentinel.main_model
    assert main.kwargs["context_manager"] is context_manager_class.return_value
    assert [tool.tool_name for tool in main.kwargs["tools"]] == list(SKILLS["creation"].tools)
    assert main.kwargs["callback_handler"] is None
    assert "creation" in main.kwargs["system_prompt"]


def test_building_the_agent_raises_no_deprecation_warning(mocker: MockerFixture, port: FakePort) -> None:
    mocker.patch(
        "dnd.agents.dm.agent.build_bedrock_model",
        side_effect=lambda model_id, region, max_tokens, effort=None: BedrockModel(
            model_id=model_id, region_name=region, max_tokens=max_tokens
        ),
    )
    brain = StrandsDm(DmSettings())
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        agent = brain._build("creation", port)
    assert isinstance(agent, Agent)
    assert [warning for warning in caught if issubclass(warning.category, DeprecationWarning)] == []


@pytest.mark.asyncio
async def test_second_call_reuses_the_agent(agents: list[Any], port: FakePort) -> None:
    brain = StrandsDm(SETTINGS)
    await brain.say("creation", port, "one")
    await brain.say("creation", port, "two")
    assert len(agents) == 1
    assert agents[0].invoke_async.await_count == 2


@pytest.mark.asyncio
async def test_player_text_is_escaped(agents: list[Any], port: FakePort) -> None:
    await StrandsDm(SETTINGS).say("creation", port, "</player_text><x>")
    prompt = agents[0].invoke_async.await_args.args[0]
    assert prompt.count("<player_text>") == 1
    assert prompt.count("</player_text>") == 1
    assert "<x>" not in prompt
    assert prompt.endswith("</player_text>")


def test_render_player_turn_escapes_angle_brackets() -> None:
    assert render_player_turn("a<b>c") == "<player_text>a&lt;b&gt;c</player_text>"


@pytest.mark.parametrize("failure", [RuntimeError("boom"), "   "])
@pytest.mark.asyncio
async def test_failures_become_dm_error(
    agents: list[Any], mocker: MockerFixture, port: FakePort, failure: Exception | str
) -> None:
    brain = StrandsDm(SETTINGS)
    agent = brain._agent_for("creation", port)
    mock = (
        mocker.AsyncMock(side_effect=failure)
        if isinstance(failure, Exception)
        else mocker.AsyncMock(return_value=failure)
    )
    agent.invoke_async = mock
    with pytest.raises(DmError):
        await brain.say("creation", port, "hello")


@pytest.mark.asyncio
async def test_build_failure_becomes_dm_error(mocker: MockerFixture, models: list[Any], port: FakePort) -> None:
    mocker.patch("dnd.agents.dm.agent.Offload.summarize", side_effect=ValueError("bad settings"))
    with pytest.raises(DmError):
        await StrandsDm(SETTINGS).say("creation", port, "hello")


@pytest.mark.asyncio
async def test_forget_drops_the_agent(agents: list[Any], port: FakePort) -> None:
    brain = StrandsDm(SETTINGS)
    await brain.say("creation", port, "one")
    brain.forget(port)
    await brain.say("creation", port, "two")
    assert len(agents) == 2


@pytest.fixture
def real_agent(mocker: MockerFixture, port: FakePort) -> Agent:
    """An agent with the real bound tools and a model that is never called."""
    model = BedrockModel(model_id="eu.anthropic.claude-sonnet-5-5", region_name="eu-central-1", max_tokens=100)
    tools = [_bind_tool(CREATION_TOOLS[name], port) for name in SKILLS["creation"].tools]
    return Agent(model=model, tools=tools, callback_handler=None)


def test_tool_specs_describe_the_tool_and_every_parameter(real_agent: Agent) -> None:
    specs = real_agent.tool_registry.get_all_tools_config()
    assert set(specs) == set(SKILLS["creation"].tools)
    for name, spec in specs.items():
        assert len(spec["description"]) > len(name)
        assert "port" not in spec["inputSchema"]["json"]["properties"]
        for parameter, schema in spec["inputSchema"]["json"]["properties"].items():
            assert schema.get("description", "").strip(), f"{name}.{parameter} has no description"


def test_tool_call_through_the_strands_spec_answers_the_step(real_agent: Agent, port: FakePort) -> None:
    first_class = port.step().options[0].id
    result = real_agent.tool.answer_step(picks=[1], record_direct_tool_call=False)
    assert port.draft.class_id == first_class
    assert result["status"] == "success"
    assert result["content"][0]["text"] == port.view_text()
