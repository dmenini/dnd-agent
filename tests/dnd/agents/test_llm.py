import time
from typing import Literal
from unittest.mock import MagicMock

import pytest
from pytest_mock import MockerFixture

from dnd.agents import BasicPolicy, Persona, PlannerError, TurnPlan
from dnd.agents.brief import render_brief
from dnd.agents.candidates import candidate_cells
from dnd.agents.llm import SYSTEM_PROMPT_PATH, NpcLlmSettings, StrandsPlanner
from dnd.agents.plan import MAX_PLAN_STEPS, EndTurnStep
from dnd.content import ContentDB
from dnd.engine import apply, new_game, party_view

BRIEF = "Plan your turn."
RAIDERS = "raiders"


MODEL_ID = "eu.anthropic.claude-sonnet-5-5"
REGION = "eu-central-1"
MAX_TOKENS = 4000


@pytest.fixture
def agent_class(mocker: MockerFixture) -> MagicMock:
    """Patch the Strands model and agent so no boto session is created."""
    mocker.patch("dnd.agents.llm.BedrockModel")
    agent: MagicMock = mocker.patch("dnd.agents.llm.Agent")
    return agent


@pytest.mark.parametrize(
    ("effort", "extra_fields"),
    [("low", {"output_config": {"effort": "low"}}), (None, None)],
)
@pytest.mark.asyncio
async def test_planner_wires_bedrock_model_and_agent(
    mocker: MockerFixture, effort: Literal["low"] | None, extra_fields: dict[str, object] | None
) -> None:
    model_class = mocker.patch("dnd.agents.llm.BedrockModel")
    agent_class = mocker.patch("dnd.agents.llm.Agent")
    plan = TurnPlan(steps=[EndTurnStep()], narration="The wolf waits.")
    agent_class.return_value.invoke_async = mocker.AsyncMock(return_value=mocker.Mock(structured_output=plan))
    settings = NpcLlmSettings(model_id=MODEL_ID, region=REGION, effort=effort, max_tokens=MAX_TOKENS)
    planner = StrandsPlanner(settings)
    model_class.assert_called_once_with(
        model_id=MODEL_ID, region_name=REGION, max_tokens=MAX_TOKENS, additional_request_fields=extra_fields
    )
    assert await planner.plan(BRIEF) == plan
    assert await planner.plan(BRIEF) == plan
    model_class.assert_called_once()  # one model, and one boto client, for all calls
    assert agent_class.call_count == 2  # a fresh agent per call, so no history grows
    system_prompt = SYSTEM_PROMPT_PATH.read_text(encoding="utf-8").replace("{max_steps}", str(MAX_PLAN_STEPS))
    assert agent_class.call_args.kwargs == {
        "model": model_class.return_value,
        "system_prompt": system_prompt,
        "callback_handler": None,
    }
    assert f"at most {MAX_PLAN_STEPS} steps" in system_prompt
    agent_class.return_value.invoke_async.assert_called_with(BRIEF, structured_output_model=TurnPlan)


@pytest.mark.parametrize(
    ("patch_target", "error"),
    [("invoke_async", RuntimeError("throttled")), ("agent", RuntimeError("bad agent config"))],
)
@pytest.mark.asyncio
async def test_strands_errors_become_planner_errors(
    agent_class: MagicMock, mocker: MockerFixture, patch_target: str, error: Exception
) -> None:
    if patch_target == "agent":
        agent_class.side_effect = error
    else:
        agent_class.return_value.invoke_async = mocker.AsyncMock(side_effect=error)
    with pytest.raises(PlannerError, match=str(error)):
        await StrandsPlanner().plan(BRIEF)


@pytest.mark.asyncio
async def test_missing_structured_output_is_planner_error(agent_class: MagicMock, mocker: MockerFixture) -> None:
    agent_class.return_value.invoke_async = mocker.AsyncMock(return_value=mocker.Mock(structured_output=None))
    with pytest.raises(PlannerError, match="structured output"):
        await StrandsPlanner().plan(BRIEF)


@pytest.mark.live
@pytest.mark.asyncio
async def test_live_plan_for_wolf_ambush(content: ContentDB) -> None:
    state, _ = new_game(content, "wolf_ambush", seed=1)
    policy = BasicPolicy()
    while state.pending is not None and state.creatures[state.pending.actor].party != RAIDERS:
        view = party_view(state, state.creatures[state.pending.actor].party)
        state, _ = apply(state, await policy.choose(view, state.pending))
    assert state.pending is not None
    actor_id = state.pending.actor
    actor = state.creatures[actor_id]
    view = party_view(state, RAIDERS)
    candidates = candidate_cells(view, state.pending, actor_id)
    brief = render_brief(view, state.pending, actor_id, Persona(name=content.monsters[actor.ref].name), candidates, [])
    print(f"\n--- brief ---\n{brief}")
    started = time.perf_counter()
    plan = await StrandsPlanner().plan(brief)
    print(f"--- plan ({time.perf_counter() - started:.1f}s) ---\n{plan.model_dump_json(indent=2)}")
    assert isinstance(plan, TurnPlan)
    assert len(plan.steps) >= 1
