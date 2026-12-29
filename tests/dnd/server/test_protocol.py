import json
from typing import Any

import pytest
from pydantic import ValidationError

from dnd.agents.resolver import Answer, Question
from dnd.content import default_content
from dnd.engine.choices import SimpleChoice
from dnd.engine.dice import D20Result
from dnd.engine.events import AttackRolled
from dnd.engine.heroes import Campaign
from dnd.server.campaigns import CampaignRegistry
from dnd.server.creation import CreationSession
from dnd.server.protocol import (
    CampaignLoad,
    CampaignLoaded,
    CampaignSave,
    CampaignSaved,
    ChatStatus,
    Choose,
    CreationAnswerMessage,
    CreationBack,
    CreationConfirm,
    CreationReply,
    CreationSay,
    CreationStart,
    CreationState,
    EntryMessage,
    Events,
    HeroAdded,
    Join,
    Load,
    NewGame,
    PreviewMove,
    QuestionEntry,
    Save,
    Say,
    SetView,
    TryFight,
    parse_client_message,
)
from tests.dnd.server.hero_helpers import make_hero

HERO = make_hero("Aria")
SAVE_PAYLOAD: dict[str, Any] = {
    "engine_version": "x",
    "content_version": "y",
    "encounter": "wolf_ambush",
    "seed": 1,
    "choices": [],
}

HERO_PAYLOAD = json.loads(HERO.model_dump_json())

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
    ({"type": "creation_start"}, CreationStart),
    ({"type": "creation_start", "campaign_id": "abc"}, CreationStart),
    ({"type": "creation_answer", "answer": {"kind": "class", "picks": ["fighter"]}}, CreationAnswerMessage),
    ({"type": "creation_back"}, CreationBack),
    ({"type": "creation_say", "text": "a sneaky knife fighter"}, CreationSay),
    ({"type": "creation_confirm"}, CreationConfirm),
    ({"type": "campaign_save"}, CampaignSave),
    ({"type": "campaign_load", "campaign": {"heroes": [HERO_PAYLOAD]}}, CampaignLoad),
    ({"type": "try_fight", "campaign_id": "abc", "seed": 3}, TryFight),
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
    json.dumps({"type": "creation_say", "text": "x" * 501}),
    json.dumps({"type": "creation_say", "text": " "}),
    json.dumps({"type": "creation_answer", "answer": {"kind": "nope"}}),
    json.dumps({"type": "try_fight"}),
    json.dumps({"type": "campaign_load", "campaign": {"heroes": []}}),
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


CAMPAIGN = Campaign(heroes=(HERO,))
CREATION_VIEW = CreationSession(default_content(), CampaignRegistry(default_content()), None, None).view()


@pytest.mark.parametrize(
    ("message", "expected_type"),
    [
        (CreationState(view=CREATION_VIEW), "creation_state"),
        (CreationReply(text="Welcome."), "creation_reply"),
        (HeroAdded(campaign_id="abc", hero=HERO), "hero_added"),
        (CampaignSaved(campaign_id="abc", campaign=CAMPAIGN), "campaign_saved"),
        (CampaignLoaded(campaign_id="abc"), "campaign_loaded"),
    ],
)
def test_creation_messages_round_trip(
    message: CreationState | CreationReply | HeroAdded | CampaignSaved | CampaignLoaded, expected_type: str
) -> None:
    restored = type(message).model_validate_json(message.model_dump_json())
    assert restored == message
    assert json.loads(message.model_dump_json())["type"] == expected_type
