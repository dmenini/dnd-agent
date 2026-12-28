import json
from typing import Any

import pytest
from pydantic import ValidationError

from dnd.agents.resolver import Answer, Question
from dnd.engine.choices import SimpleChoice
from dnd.engine.dice import D20Result
from dnd.engine.events import AttackRolled
from dnd.server.protocol import (
    ChatStatus,
    Choose,
    EntryMessage,
    Events,
    Join,
    Load,
    NewGame,
    PreviewMove,
    QuestionEntry,
    Save,
    Say,
    SetView,
    parse_client_message,
)

SAVE_PAYLOAD: dict[str, Any] = {
    "engine_version": "x",
    "content_version": "y",
    "encounter": "wolf_ambush",
    "seed": 1,
    "choices": [],
}

VALID_MESSAGES = [
    ({"type": "new_game"}, NewGame),
    ({"type": "new_game", "encounter": "wolf_ambush", "seed": 7}, NewGame),
    ({"type": "join", "game_id": "abc"}, Join),
    (
        {"type": "choose", "choice": {"type": "attack", "attack": "bite", "target": "wolf_1"}, "prompt_id": 3},
        Choose,
    ),
    ({"type": "preview_move", "to": [1, 2], "via": [[1, 1]]}, PreviewMove),
    ({"type": "say", "text": "hello"}, Say),
    ({"type": "save"}, Save),
    ({"type": "load", "save": SAVE_PAYLOAD}, Load),
    ({"type": "set_view", "debug": True}, SetView),
]

INVALID_MESSAGES = [
    "not json",
    json.dumps({"type": "nope"}),
    json.dumps({"type": "join"}),
    json.dumps({"type": "choose", "choice": {"type": "dance"}, "prompt_id": 1}),
    json.dumps({"type": "choose", "choice": {"type": "end_turn"}}),
    json.dumps({"type": "preview_move", "to": [0, 0], "via": [[0, 1]] * 11}),
    json.dumps({"type": "say", "text": "x" * 501}),
    json.dumps({"type": "say", "text": ""}),
    json.dumps({"type": "say", "text": "   \n"}),
]


@pytest.mark.parametrize(("payload", "expected_type"), VALID_MESSAGES)
def test_parse_client_message(payload: dict[str, Any], expected_type: type) -> None:
    assert isinstance(parse_client_message(json.dumps(payload)), expected_type)


def test_say_text_is_stripped() -> None:
    message = parse_client_message(json.dumps({"type": "say", "text": "  hello \n"}))
    assert isinstance(message, Say)
    assert message.text == "hello"


@pytest.mark.parametrize("raw", INVALID_MESSAGES)
def test_parse_rejects(raw: str) -> None:
    with pytest.raises(ValidationError):
        parse_client_message(raw)


EVENT = AttackRolled(
    actor="a",
    target="b",
    attack="bite",
    d20=D20Result(mode="normal", rolls=[12], kept=12),
    contributions=[],
    total=15,
    target_ac=13,
    hit=True,
    crit=False,
)


QUESTION_ENTRY = QuestionEntry(
    question=Question(text="Which?", answers=[Answer(label="End", choice=SimpleChoice(type="end_turn"))]),
    prompt_id=4,
)


@pytest.mark.parametrize(
    ("message", "expected_type"),
    [
        (Events(events=[EVENT]), "events"),
        (SetView(debug=True), "set_view"),
        (EntryMessage(entry=QUESTION_ENTRY), "entry"),
        (ChatStatus(busy=True), "chat_status"),
    ],
)
def test_message_round_trips(message: Events | SetView | EntryMessage | ChatStatus, expected_type: str) -> None:
    restored = type(message).model_validate_json(message.model_dump_json())
    assert restored == message
    assert json.loads(message.model_dump_json())["type"] == expected_type
