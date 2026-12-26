import time

import pytest
from pytest_mock import MockerFixture

from dnd.agents import BasicPolicy, Persona, PlannerError, TurnPlan
from dnd.agents.brief import render_brief
from dnd.agents.candidates import candidate_cells
from dnd.agents.llm import StrandsPlanner
from dnd.agents.plan import EndTurnStep
from dnd.content import ContentDB
from dnd.engine import apply, new_game, party_view

BRIEF = "Plan your turn."
RAIDERS = "raiders"


@pytest.mark.asyncio
async def test_strands_errors_become_planner_errors(mocker: MockerFixture) -> None:
    mocker.patch("strands.Agent.invoke_async", side_effect=RuntimeError("throttled"))
    with pytest.raises(PlannerError, match="throttled"):
        await StrandsPlanner().plan(BRIEF)


@pytest.mark.asyncio
async def test_missing_structured_output_is_planner_error(mocker: MockerFixture) -> None:
    mocker.patch("strands.Agent.invoke_async", return_value=mocker.Mock(structured_output=None))
    with pytest.raises(PlannerError, match="structured output"):
        await StrandsPlanner().plan(BRIEF)


@pytest.mark.asyncio
async def test_plan_returns_the_structured_output(mocker: MockerFixture) -> None:
    plan = TurnPlan(steps=[EndTurnStep()], narration="The wolf waits.")
    invoke = mocker.patch("strands.Agent.invoke_async", return_value=mocker.Mock(structured_output=plan))
    assert await StrandsPlanner().plan(BRIEF) == plan
    assert invoke.call_args.kwargs == {"structured_output_model": TurnPlan}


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
