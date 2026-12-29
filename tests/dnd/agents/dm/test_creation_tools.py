from typing import Any

import pytest

from dnd.agents.dm.creation_tools import (
    answer_step,
    confirm_hero,
    go_back,
    load_events,
    suggest_scores,
)
from dnd.content import default_content
from tests.dnd.agents.dm.fake_port import FakePort, port_at

CONTENT = default_content()
CLASS_COUNT = 5


@pytest.fixture
def class_port() -> FakePort:
    return port_at(CONTENT, "class")


def test_answer_step_maps_numbers_to_ids(class_port: FakePort) -> None:
    options = class_port.step().options
    message = answer_step(class_port, picks=[2])
    assert class_port.draft.class_id == options[1].id
    assert not message.startswith("Cannot:")


@pytest.mark.parametrize(
    ("kind", "arguments"),
    [
        ("skills", {"picks": [0, 1, 2]}),
        ("skills", {"picks": [1, 99, 2]}),
        ("skills", {"picks": [1]}),
        ("skills", {"picks": [1, 1, 2]}),
        ("skills", {"picks": None}),
        ("abilities", {"scores": {"str": 15, "dex": 15, "con": 13, "int": 12, "wis": 10, "cha": 8}}),
        ("abilities", {"picks": [1]}),
        ("profile", {"name": "   "}),
        ("profile", {"name": "x" * 100}),
        ("review", {"picks": [1]}),
    ],
)
def test_answer_step_returns_a_message_on(kind: str, arguments: dict[str, Any]) -> None:
    port = port_at(CONTENT, kind)
    before = port.draft
    message = answer_step(port, **arguments)
    assert message.startswith("Cannot:")
    assert port.draft == before


def test_answer_step_returns_the_next_step() -> None:
    port = port_at(CONTENT, "abilities")
    scores = port.recommended_scores()
    message = answer_step(port, scores=scores)
    assert port.step().kind == "skills"
    assert message == port.view_text()


def test_answer_step_builds_the_profile() -> None:
    port = port_at(CONTENT, "profile")
    answer_step(port, name=" Aria ", icon="A", backstory="Sellsword.", personality="Dry", alignment="CN")
    assert port.draft.profile is not None
    assert (port.draft.profile.name, port.draft.profile.alignment) == ("Aria", "CN")
    assert port.step().kind == "review"


def test_go_back_on_empty_draft_says_so(class_port: FakePort) -> None:
    assert "nothing to go back" in go_back(class_port).lower()


def test_go_back_returns_to_the_previous_step() -> None:
    port = port_at(CONTENT, "skills")
    assert go_back(port) == port.view_text()
    assert port.step().kind == "abilities"


def test_suggest_scores_only_on_abilities_step() -> None:
    assert "15" in suggest_scores(port_at(CONTENT, "abilities"))
    assert suggest_scores(port_at(CONTENT, "skills")).startswith("Cannot:")


def test_confirm_before_review_is_a_message() -> None:
    port = port_at(CONTENT, "skills")
    assert confirm_hero(port).startswith("Cannot:")
    assert port.confirmed == 0


def test_confirm_on_review_names_the_hero() -> None:
    port = port_at(CONTENT, "review")
    assert "Aria Vale" in confirm_hero(port)
    assert port.confirmed == 1


def test_load_events_pages_the_log(class_port: FakePort) -> None:
    for number in range(5):
        class_port.events.append("player", f"line {number}")
    text = load_events(class_port, since=2, limit=2)
    assert "#2 player: line 2" in text
    assert "#3 player: line 3" in text
    assert "line 4" not in text
    assert load_events(class_port, since=100) == "No events."
    assert load_events(class_port, kind="bogus") == "No events."
