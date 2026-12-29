import asyncio
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter
from pytest_mock import MockerFixture
from starlette.testclient import WebSocketTestSession
from starlette.websockets import WebSocketDisconnect

from dnd.agents import BasicPolicy
from dnd.agents.resolver import KeywordTextResolver
from dnd.content import default_content
from dnd.engine.choices import SimpleChoice
from dnd.engine.events import EncounterEnded
from dnd.engine.heroes import Hero
from dnd.engine.saves import ENGINE_VERSION, SaveFile
from dnd.server.app import create_app
from dnd.server.games import GameRegistry, basic_npcs
from dnd.server.protocol import (
    ChatStatus,
    Choose,
    EntryMessage,
    Error,
    Events,
    Joined,
    Log,
    Prompt,
    Saved,
    SayEntry,
    ServerMessage,
    Snapshot,
)

SEED = 6  # wolf_ambush: four raiders act, then Bram, then Aria
END_TURN = SimpleChoice(type="end_turn")
SERVER_MESSAGE = TypeAdapter[ServerMessage](ServerMessage)
GARBAGE = [
    "not json",
    "[]",
    "{}",
    '{"type": "nope"}',
    '{"type": "say", "text": 5}',
    '{"type": "say", "text": "' + "x" * 501 + '"}',
    '{"type": "join"}',
    '{"type": "new_game", "extra": 1}',
    '{"type": "preview_move", "to": [1, 1], "via": ' + str([[1, 1]] * 11) + "}",
]


ALLOWED_ORIGINS = {"http://127.0.0.1:8000", "http://localhost:8000"}


@pytest.fixture
def client(keyword_resolver: KeywordTextResolver) -> Iterator[TestClient]:
    registry = GameRegistry(default_content(), basic_npcs, resolver=keyword_resolver, allow_dm_view=True)
    with TestClient(create_app(registry)) as test_client:
        yield test_client


def receive(socket: WebSocketTestSession) -> ServerMessage:
    return SERVER_MESSAGE.validate_json(socket.receive_text())


def receive_until[T: ServerMessage](socket: WebSocketTestSession, kind: type[T]) -> T:
    while True:
        message = receive(socket)
        if isinstance(message, kind):
            return message


@pytest.mark.parametrize(
    "raw",
    [
        '{"type": "choose", "choice": {"type": "end_turn"}, "prompt_id": 1}',
        '{"type": "say", "text": "hi"}',
        '{"type": "save"}',
    ],
)
def test_message_before_game_is_no_game(client: TestClient, raw: str) -> None:
    with client.websocket_connect("/ws") as socket:
        socket.send_text(raw)
        message = receive(socket)
    assert isinstance(message, Error)
    assert message.code == "no_game"


@pytest.mark.parametrize("raw", GARBAGE)
def test_bad_messages_keep_socket_open(client: TestClient, raw: str) -> None:
    with client.websocket_connect("/ws") as socket:
        socket.send_text(raw)
        message = receive(socket)
        assert isinstance(message, Error)
        assert message.code == "bad_message"
        socket.send_text(f'{{"type": "new_game", "seed": {SEED}}}')
        assert isinstance(receive(socket), Joined)


def test_unknown_encounter_is_bad_message(client: TestClient) -> None:
    with client.websocket_connect("/ws") as socket:
        socket.send_text('{"type": "new_game", "encounter": "nowhere"}')
        message = receive(socket)
    assert isinstance(message, Error)
    assert message.code == "bad_message"


def test_new_game_then_join_from_second_socket(client: TestClient) -> None:
    with client.websocket_connect("/ws") as first, client.websocket_connect("/ws") as second:
        first.send_text(f'{{"type": "new_game", "seed": {SEED}}}')
        joined = receive(first)
        assert isinstance(joined, Joined)
        second.send_text(f'{{"type": "join", "game_id": "{joined.game_id}"}}')
        second_joined = receive(second)
        assert isinstance(second_joined, Joined)
        assert second_joined.game_id == joined.game_id
        closed = first.receive()
        while closed["type"] != "websocket.close":
            closed = first.receive()
        assert closed["code"] == 4000


def test_new_game_on_joined_socket_switches_game(client: TestClient) -> None:
    with client.websocket_connect("/ws") as socket:
        socket.send_text(f'{{"type": "new_game", "seed": {SEED}}}')
        old = receive(socket)
        assert isinstance(old, Joined)
        receive_until(socket, Prompt)
        socket.send_text(f'{{"type": "new_game", "seed": {SEED + 1}}}')
        new = receive_until(socket, Joined)
        assert new.game_id != old.game_id
        socket.send_text(f'{{"type": "join", "game_id": "{old.game_id}"}}')
        assert receive_until(socket, Joined).game_id == old.game_id


def test_scripted_game_plays_to_the_end(client: TestClient) -> None:
    policy = BasicPolicy()
    with client.websocket_connect("/ws") as socket:
        socket.send_text(f'{{"type": "new_game", "seed": {SEED}}}')
        snapshot: Snapshot | None = None
        ended = False
        while not ended:
            message = receive(socket)
            if isinstance(message, Snapshot):
                snapshot = message
            elif isinstance(message, Events):
                ended = any(isinstance(event, EncounterEnded) for event in message.events)
            elif isinstance(message, Prompt) and not ended:
                assert snapshot is not None
                choice = asyncio.run(policy.choose(snapshot.view, message.pending))
                socket.send_text(Choose(choice=choice, prompt_id=message.prompt_id).model_dump_json())
        socket.send_text('{"type": "choose", "choice": {"type": "end_turn"}, "prompt_id": 0}')
        error = receive_until(socket, Error)
    assert error.code == "game_over"


def test_second_choose_for_the_same_prompt_is_not_your_turn(client: TestClient) -> None:
    with client.websocket_connect("/ws") as socket:
        socket.send_text(f'{{"type": "new_game", "seed": {SEED}}}')
        bram = receive_until(socket, Prompt)
        assert bram.pending.actor == "bram"
        socket.send_text('{"type": "save"}')
        before = receive_until(socket, Saved).save
        end_turn = Choose(choice=END_TURN, prompt_id=bram.prompt_id).model_dump_json()
        socket.send_text(end_turn)
        socket.send_text(end_turn)
        error: Error | None = None
        aria: Prompt | None = None
        while error is None or aria is None:
            message = receive(socket)
            if isinstance(message, Error):
                error = message
            elif isinstance(message, Prompt):
                aria = message
        socket.send_text('{"type": "save"}')
        after = receive_until(socket, Saved).save
    assert error.code == "not_your_turn"
    assert aria.pending.actor == "aria"
    assert aria.prompt_id > bram.prompt_id
    assert after.choices == [*before.choices, END_TURN]


def test_save_then_load(client: TestClient) -> None:
    with client.websocket_connect("/ws") as socket:
        socket.send_text(f'{{"type": "new_game", "seed": {SEED}}}')
        joined = receive(socket)
        assert isinstance(joined, Joined)
        receive_until(socket, Prompt)
        socket.send_text('{"type": "save"}')
        saved = receive_until(socket, Saved)
        socket.send_text(f'{{"type": "join", "game_id": "{joined.game_id}"}}')
        receive_until(socket, Joined)
        original_log = receive_until(socket, Log)
        socket.send_text(f'{{"type": "load", "save": {saved.save.model_dump_json()}}}')
        loaded = receive_until(socket, Joined)
        loaded_log = receive_until(socket, Log)
    assert loaded.game_id != joined.game_id
    assert loaded_log == original_log


OLD_SAVE = (
    '{"type": "load", "save": {"engine_version": "0.7.0", "content_version": "old", "encounter": "wolf_ambush", '
    '"seed": 1, "choices": [{"type": "attack", "attack": "greataxe", "target": "wolf", "bonus": false, '
    '"reckless": false}]}}'
)


def test_a_save_from_another_engine_version_is_incompatible_even_when_it_does_not_parse(client: TestClient) -> None:
    with client.websocket_connect("/ws") as socket:
        socket.send_text(OLD_SAVE)
        message = receive(socket)
        assert isinstance(message, Error)
        assert message.code == "incompatible_save"
        assert "0.7.0" in message.message
        socket.send_text(f'{{"type": "new_game", "seed": {SEED}}}')
        assert isinstance(receive(socket), Joined)


def test_set_view_message(client: TestClient) -> None:
    with client.websocket_connect("/ws") as socket:
        socket.send_text(f'{{"type": "new_game", "seed": {SEED}}}')
        receive_until(socket, Prompt)
        socket.send_text('{"type": "set_view", "debug": true}')
        log = receive(socket)
        snapshot = receive(socket)
    assert isinstance(log, Log)
    assert isinstance(snapshot, Snapshot)
    assert snapshot.view.debug is True


def test_set_view_without_permission_is_refused(keyword_resolver: KeywordTextResolver) -> None:
    registry = GameRegistry(default_content(), basic_npcs, resolver=keyword_resolver)
    with TestClient(create_app(registry)) as test_client, test_client.websocket_connect("/ws") as socket:
        socket.send_text(f'{{"type": "new_game", "seed": {SEED}}}')
        receive_until(socket, Prompt)
        socket.send_text('{"type": "set_view", "debug": true}')
        error = receive(socket)
    assert isinstance(error, Error)
    assert error.code == "dm_view_disabled"


def test_binary_frame_is_bad_message_and_keeps_socket_open(client: TestClient) -> None:
    with client.websocket_connect("/ws") as socket:
        socket.send_bytes(b"\x00\x01")
        message = receive(socket)
        assert isinstance(message, Error)
        assert message.code == "bad_message"
        socket.send_text(f'{{"type": "new_game", "seed": {SEED}}}')
        assert isinstance(receive(socket), Joined)


def test_unexpected_error_is_logged_and_closes_socket(
    client: TestClient, mocker: MockerFixture, caplog: pytest.LogCaptureFixture
) -> None:
    mocker.patch.object(GameRegistry, "create", side_effect=ZeroDivisionError)
    with client.websocket_connect("/ws") as socket:
        socket.send_text('{"type": "new_game"}')
        with pytest.raises(WebSocketDisconnect):
            socket.receive_text()
    assert "websocket handler failed" in caplog.text


@pytest.mark.parametrize("headers", [{}, {"origin": "http://127.0.0.1:8000"}, {"origin": "http://localhost:8000"}])
def test_local_or_missing_origin_is_accepted(headers: dict[str, str], keyword_resolver: KeywordTextResolver) -> None:
    registry = GameRegistry(default_content(), basic_npcs, resolver=keyword_resolver)
    with (
        TestClient(create_app(registry, allowed_origins=ALLOWED_ORIGINS)) as test_client,
        test_client.websocket_connect("/ws", headers=headers) as socket,
    ):
        socket.send_text(f'{{"type": "new_game", "seed": {SEED}}}')
        assert isinstance(receive(socket), Joined)


@pytest.mark.parametrize(
    ("allowed_origins", "origin"),
    [
        (ALLOWED_ORIGINS, "https://evil.example"),
        (ALLOWED_ORIGINS, "http://127.0.0.1:9000"),
        (None, "http://127.0.0.1:8000"),
    ],
)
def test_foreign_origin_is_refused(
    allowed_origins: set[str] | None, origin: str, keyword_resolver: KeywordTextResolver
) -> None:
    registry = GameRegistry(default_content(), basic_npcs, resolver=keyword_resolver)
    with (
        TestClient(create_app(registry, allowed_origins=allowed_origins)) as test_client,
        pytest.raises(WebSocketDisconnect) as refused,
        test_client.websocket_connect("/ws", headers={"origin": origin}),
    ):
        pass
    assert refused.value.code == 1008


def test_say_over_socket_resolves_typed_text_into_the_choice(client: TestClient) -> None:
    with client.websocket_connect("/ws") as socket:
        socket.send_text(f'{{"type": "new_game", "seed": {SEED}}}')
        first = receive_until(socket, Prompt)
        socket.send_text('{"type": "say", "text": "end turn"}')
        entry = receive_until(socket, EntryMessage)
        assert entry.entry == SayEntry(text="end turn")
        assert receive_until(socket, ChatStatus).busy is True
        assert receive_until(socket, ChatStatus).busy is False
        second = receive_until(socket, Prompt)
    assert second.prompt_id == first.prompt_id + 1


@pytest.mark.parametrize(
    "hero_changes",
    [{"dead": True}, {"damage_taken": 999}, {"items": {"no_such_item": 1}}],
)
def test_a_save_with_bad_heroes_is_incompatible_not_a_crash(client: TestClient, hero_changes: dict[str, Any]) -> None:
    content = default_content()
    hero = Hero.fresh(content.characters["aria"]).model_copy(update=hero_changes)
    save = SaveFile(
        engine_version=ENGINE_VERSION,
        content_version=content.version,
        encounter="wolf_ambush",
        seed=SEED,
        choices=[],
        heroes=[hero],
        hero_party="heroes",
    )
    with client.websocket_connect("/ws") as socket:
        socket.send_text(f'{{"type": "load", "save": {save.model_dump_json()}}}')
        message = receive(socket)
        assert isinstance(message, Error)
        assert message.code == "incompatible_save"
        socket.send_text(f'{{"type": "new_game", "seed": {SEED}}}')
        assert isinstance(receive(socket), Joined)
