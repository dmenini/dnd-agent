import pytest

from dnd.agents.plan import AttackStep, EndTurnStep, MoveStep, PlannerError, SimpleStep, TurnPlan, UseStep
from dnd.server.play import InspectingPlanner

BRIEF = "BRIEF-TEXT-MARKER"
PLAN = TurnPlan(
    steps=[
        MoveStep(cell="P2"),
        AttackStep(attack="bite", target="aria"),
        SimpleStep(type="dash"),
        UseStep(action="potion", target="bram"),
        EndTurnStep(),
    ],
    narration="The wolf lunges.",
    intent="reach the cleric",
)


class _FakePlanner:
    def __init__(self, error: Exception | None = None) -> None:
        self._error = error

    async def plan(self, brief: str) -> TurnPlan:
        if self._error is not None:
            raise self._error
        return PLAN


@pytest.mark.asyncio
async def test_inspecting_planner_prints_steps_and_returns_plan() -> None:
    lines: list[str] = []
    result = await InspectingPlanner(_FakePlanner(), lines.append).plan(BRIEF)
    assert result is PLAN
    assert lines[:5] == [
        "  1. move P2",
        "  2. attack aria with bite",
        "  3. simple dash",
        "  4. use potion on bram",
        "  5. end turn",
    ]
    assert "  intent: reach the cleric" in lines
    assert '  narration: "The wolf lunges."' in lines


@pytest.mark.parametrize("show_brief", [True, False])
@pytest.mark.asyncio
async def test_inspecting_planner_shows_brief_only_when_asked(show_brief: bool) -> None:
    lines: list[str] = []
    await InspectingPlanner(_FakePlanner(), lines.append, show_brief=show_brief).plan(BRIEF)
    assert (BRIEF in lines) is show_brief
    assert ("--- brief ---" in lines) is show_brief


@pytest.mark.asyncio
async def test_inspecting_planner_reports_and_reraises_failure() -> None:
    lines: list[str] = []
    error = PlannerError("boom")
    with pytest.raises(PlannerError) as raised:
        await InspectingPlanner(_FakePlanner(error), lines.append).plan(BRIEF)
    assert raised.value is error
    assert any(line.startswith("  planner failed:") for line in lines)
