import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession

from dnd.agents.dm.brain import DmBrain
from dnd.agents.resolver import KeywordTextResolver
from dnd.content import default_content
from dnd.engine.creation import Answer
from dnd.engine.heroes import Campaign, Hero
from dnd.server.app import create_app
from dnd.server.campaigns import MAX_PARTY, CampaignRegistry
from dnd.server.games import GameRegistry, basic_npcs
from dnd.server.protocol import (
    CampaignLoad,
    CampaignLoaded,
    CampaignSave,
    CampaignSaved,
    ClientMessage,
    CreationAnswerMessage,
    CreationBack,
    CreationConfirm,
    CreationReply,
    CreationSay,
    CreationStart,
    CreationState,
    Error,
    HeroAdded,
    Joined,
    Snapshot,
    TryFight,
)
from tests.dnd.engine.creation_helpers import first_legal_answer
from tests.dnd.server.brains import BRAIN_REPLY, AnsweringBrain, ConfirmingBrain
from tests.dnd.server.hero_helpers import make_hero
from tests.dnd.server.test_app import receive, receive_until

CONTENT = default_content()
SEED = 4


def make_client(*, allow_dm_view: bool = True, brain: DmBrain | None = None) -> TestClient:
    registry = GameRegistry(CONTENT, basic_npcs, resolver=KeywordTextResolver(), allow_dm_view=allow_dm_view)
    return TestClient(create_app(registry, campaigns=CampaignRegistry(CONTENT), brain=brain))


def send(socket: WebSocketTestSession, message: ClientMessage) -> None:
    socket.send_text(message.model_dump_json())


def start(socket: WebSocketTestSession, campaign_id: str | None = None) -> CreationState:
    send(socket, CreationStart(campaign_id=campaign_id))
    return receive_until(socket, CreationState)


def build_hero(socket: WebSocketTestSession, state: CreationState) -> HeroAdded:
    """Answer every step with the first legal answer, then confirm."""
    send(socket, CreationAnswerMessage(answer=Answer(kind="class", picks=("fighter",))))
    state = receive_until(socket, CreationState)
    while not state.view.complete:
        send(socket, CreationAnswerMessage(answer=first_legal_answer(CONTENT, state.view.draft)))
        state = receive_until(socket, CreationState)
    send(socket, CreationConfirm())
    return receive_until(socket, HeroAdded)


def walk_to_review(socket: WebSocketTestSession, state: CreationState) -> None:
    send(socket, CreationAnswerMessage(answer=Answer(kind="class", picks=("fighter",))))
    state = receive_until(socket, CreationState)
    while not state.view.complete:
        send(socket, CreationAnswerMessage(answer=first_legal_answer(CONTENT, state.view.draft)))
        state = receive_until(socket, CreationState)


def test_review_step_refuses_a_review_answer() -> None:
    with make_client() as client, client.websocket_connect("/ws") as socket:
        walk_to_review(socket, start(socket))
        send(socket, CreationAnswerMessage(answer=Answer(kind="review")))
        assert receive_until(socket, Error).code == "illegal_answer"
        send(socket, CreationBack())
        assert receive_until(socket, CreationState).view.complete is False


def test_start_on_a_full_party_is_refused() -> None:
    with make_client() as client, client.websocket_connect("/ws") as socket:
        campaign_id = _load_party(socket, MAX_PARTY)
        send(socket, CreationStart(campaign_id=campaign_id))
        assert receive_until(socket, Error).code == "party_full"


def test_confirm_sends_the_hero_before_the_new_state() -> None:
    with make_client() as client, client.websocket_connect("/ws") as socket:
        walk_to_review(socket, start(socket))
        send(socket, CreationConfirm())
        assert [type(receive(socket)) for _ in range(2)] == [HeroAdded, CreationState]


def test_say_that_confirms_sends_the_hero_before_the_new_state() -> None:
    with make_client(brain=ConfirmingBrain()) as client, client.websocket_connect("/ws") as socket:
        walk_to_review(socket, start(socket))
        send(socket, CreationSay(text="yes, add them"))
        frames = [receive(socket) for _ in range(3)]
        assert frames[0] == CreationReply(text=BRAIN_REPLY)
        assert [type(frame) for frame in frames] == [CreationReply, HeroAdded, CreationState]


def test_creation_flow_to_hero_added() -> None:
    with make_client() as client, client.websocket_connect("/ws") as socket:
        state = start(socket)
        assert state.view.step.kind == "class"
        added = build_hero(socket, state)
        assert added.hero.definition.class_id == "fighter"
        fresh = receive_until(socket, CreationState)
        assert (fresh.view.step.kind, fresh.view.party_size) == ("class", 1)


def test_free_text_gets_a_reply_and_advances() -> None:
    with make_client(brain=AnsweringBrain()) as client, client.websocket_connect("/ws") as socket:
        start(socket)
        send(socket, CreationSay(text="a sturdy soldier"))
        assert receive(socket) == CreationReply(text=BRAIN_REPLY)
        state = receive(socket)
        assert isinstance(state, CreationState)
        assert state.view.step.kind == "abilities"


def test_free_text_without_brain_uses_fixed_text() -> None:
    with make_client() as client, client.websocket_connect("/ws") as socket:
        start(socket)
        send(socket, CreationSay(text="hello"))
        reply = receive_until(socket, CreationReply)
    assert "class" in reply.text.lower()


def _bad_campaign_load() -> ClientMessage:
    hero = make_hero("Aria")
    definition = hero.definition.model_copy(update={"weapons": ["not_a_weapon"]})
    return CampaignLoad(campaign=Campaign(heroes=(hero.model_copy(update={"definition": definition}),)))


@pytest.mark.parametrize(
    ("setup", "message", "code"),
    [
        ([], CreationAnswerMessage(answer=Answer(kind="class", picks=("fighter",))), "no_creation"),
        ([], CreationBack(), "no_creation"),
        ([], CreationSay(text="hi"), "no_creation"),
        ([], CreationConfirm(), "no_creation"),
        ([], CampaignSave(), "no_creation"),
        ([CreationStart()], CreationAnswerMessage(answer=Answer(kind="class", picks=("nope",))), "illegal_answer"),
        ([CreationStart()], CreationConfirm(), "illegal_answer"),
        ([CreationStart()], CampaignSave(), "no_campaign"),
        ([], CreationStart(campaign_id="nope"), "no_campaign"),
        ([], TryFight(campaign_id="nope"), "no_campaign"),
        ([], _bad_campaign_load(), "bad_campaign"),
    ],
)
def test_creation_errors_keep_the_socket_open(setup: list[ClientMessage], message: ClientMessage, code: str) -> None:
    with make_client() as client, client.websocket_connect("/ws") as socket:
        for earlier in setup:
            send(socket, earlier)
            receive_until(socket, CreationState)
        send(socket, message)
        error = receive_until(socket, Error)
        assert error.code == code
        assert start(socket).view.step.kind == "class"


def test_fifth_hero_is_refused() -> None:
    with make_client() as client, client.websocket_connect("/ws") as socket:
        state = start(socket)
        for _ in range(MAX_PARTY):
            build_hero(socket, state)
            state = receive_until(socket, CreationState)
        send(socket, CreationAnswerMessage(answer=Answer(kind="class", picks=("fighter",))))
        state = receive_until(socket, CreationState)
        while not state.view.complete:
            send(socket, CreationAnswerMessage(answer=first_legal_answer(CONTENT, state.view.draft)))
            state = receive_until(socket, CreationState)
        send(socket, CreationConfirm())
        assert receive_until(socket, Error).code == "party_full"
        send(socket, CreationBack())
        assert receive_until(socket, CreationState).view.step.kind == "profile"


def test_campaign_save_and_load_roundtrip() -> None:
    with make_client() as client, client.websocket_connect("/ws") as socket:
        build_hero(socket, start(socket))
        send(socket, CampaignSave())
        saved = receive_until(socket, CampaignSaved)
        send(socket, CampaignLoad(campaign=Campaign.model_validate_json(saved.campaign.model_dump_json())))
        loaded = receive_until(socket, CampaignLoaded)
        assert loaded.campaign_id != saved.campaign_id
        assert start(socket, loaded.campaign_id).view.party_size == 1


def _load_party(socket: WebSocketTestSession, size: int) -> str:
    heroes: list[Hero] = []
    for number in range(size):
        heroes.append(make_hero(f"Hero {number}", tuple(hero.definition.id for hero in heroes)))
    send(socket, CampaignLoad(campaign=Campaign(heroes=tuple(heroes))))
    return receive_until(socket, CampaignLoaded).campaign_id


def test_try_fight_requires_dm_flag() -> None:
    with make_client(allow_dm_view=False) as client, client.websocket_connect("/ws") as socket:
        campaign_id = _load_party(socket, 1)
        send(socket, TryFight(campaign_id=campaign_id))
        assert receive_until(socket, Error).code == "dev_only"


def test_try_fight_starts_a_game_with_the_heroes() -> None:
    with make_client() as client, client.websocket_connect("/ws") as socket:
        campaign_id = _load_party(socket, 2)
        send(socket, TryFight(campaign_id=campaign_id, seed=SEED))
        receive_until(socket, Joined)
        view = receive_until(socket, Snapshot).view
    assert {"hero_hero_0", "hero_hero_1"} <= {creature.id for creature in view.creatures}


def test_try_fight_refuses_too_many_heroes() -> None:
    with make_client() as client, client.websocket_connect("/ws") as socket:
        campaign_id = _load_party(socket, 3)
        send(socket, TryFight(campaign_id=campaign_id))
        assert receive_until(socket, Error).code == "bad_message"
        assert start(socket).view.step.kind == "class"


def test_socket_close_closes_the_session() -> None:
    brain = AnsweringBrain()
    with make_client(brain=brain) as client:
        with client.websocket_connect("/ws") as socket:
            start(socket)
        assert len(brain.forgotten) == 1
