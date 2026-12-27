import pytest

from dnd.agents import TurnPlan
from dnd.engine.choices import (
    AttackChoice,
    AttackOption,
    Choice,
    MoveChoice,
    MoveOption,
    OpportunityAttackChoice,
    OpportunityAttackOption,
    Option,
    PendingChoice,
    SimpleChoice,
    SimpleOption,
    UseChoice,
    UseOption,
)
from dnd.engine.events import TurnStarted
from dnd.server.client import build_choice, option_lines, render_message
from dnd.server.protocol import Error, Events, EventsEntry, Log, Narration, NarrationEntry, NpcPlan, Prompt, SayEntry

NAMES = {"hero": "Aldric", "wolf1": "Wolf", "wolf2": "Dire Wolf"}

ATTACK = AttackOption(label="Attack (longsword)", attack="longsword", targets=["wolf1", "wolf2"])
SINGLE_ATTACK = AttackOption(label="Attack (longsword)", attack="longsword", targets=["wolf1"])
USE = UseOption(label="Use (second wind)", cost="bonus_action", action="second_wind", targets=["hero"])
MOVE = MoveOption(label="Move", reachable={"3,3": 5})
SIMPLE = SimpleOption(type="dodge", label="Dodge", cost="action")
OPPORTUNITY = OpportunityAttackOption(label="Opportunity attack", attack="longsword", target="wolf1")


@pytest.mark.parametrize(
    ("option", "answer", "expected"),
    [
        (ATTACK, "2", AttackChoice(attack="longsword", target="wolf2")),
        (SINGLE_ATTACK, "", AttackChoice(attack="longsword", target="wolf1")),
        (USE, "", UseChoice(action="second_wind", target="hero")),
        (OPPORTUNITY, "", OpportunityAttackChoice(attack="longsword", target="wolf1")),
        (MOVE, "5,4", MoveChoice(to=(5, 4))),
        (MOVE, "3,3 4,3 5,4", MoveChoice(to=(5, 4), via=[(3, 3), (4, 3)])),
        (SIMPLE, "", SimpleChoice(type="dodge")),
    ],
)
def test_build_choice(option: Option, answer: str, expected: Choice) -> None:
    assert build_choice(option, answer) == expected


@pytest.mark.parametrize(
    ("option", "answer"),
    [(ATTACK, "x"), (ATTACK, "9"), (ATTACK, "0"), (ATTACK, ""), (MOVE, "3"), (MOVE, "x,y"), (MOVE, ""), (SIMPLE, "1")],
)
def test_build_choice_rejects(option: Option, answer: str) -> None:
    with pytest.raises(ValueError, match=r"."):
        build_choice(option, answer)


def test_option_lines_number_options_and_name_targets() -> None:
    pending = PendingChoice(actor="hero", kind="turn", options=[ATTACK, SIMPLE])
    lines = option_lines(pending, NAMES)
    assert lines[0] == "1. Attack (longsword) -> 1) Wolf 2) Dire Wolf"
    assert lines[1] == "2. Dodge"


def test_render_events_uses_describe_event() -> None:
    lines = render_message(Events(events=[TurnStarted(actor="hero", round=2)]), NAMES)
    assert lines == ["== Round 2: Aldric's turn =="]


def test_render_log_entries() -> None:
    log = Log(
        entries=[
            EventsEntry(events=[TurnStarted(actor="wolf1", round=1)]),
            NarrationEntry(actor="wolf1", text="It snarls."),
            SayEntry(text="hello"),
        ]
    )
    assert render_message(log, NAMES) == ["== Round 1: Wolf's turn ==", "  » It snarls.", "  you: hello"]


def test_render_narration() -> None:
    assert render_message(Narration(actor="wolf1", text="Growl"), NAMES) == ["  » Growl"]


def test_render_npc_plan() -> None:
    plan = NpcPlan(actor="wolf1", plan=TurnPlan(steps=[], narration="It circles."), latency_s=1.25)
    assert render_message(plan, NAMES) == ["  plan Wolf (1.2s): It circles."]


def test_render_error() -> None:
    assert render_message(Error(code="not_your_turn", message="wait"), NAMES) == ["! not_your_turn: wait"]


def test_render_prompt() -> None:
    pending = PendingChoice(actor="hero", kind="turn", options=[SIMPLE])
    assert render_message(Prompt(prompt_id=1, pending=pending), NAMES) == ["Aldric:", "1. Dodge"]
