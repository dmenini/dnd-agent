"""FastAPI app: one WebSocket endpoint that drives games from `GameRegistry`."""

import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from starlette.websockets import WebSocketState

from dnd.engine.saves import ENGINE_VERSION
from dnd.server.games import Game, GameError, GameRegistry
from dnd.server.protocol import (
    Choose,
    ClientMessage,
    Error,
    Join,
    Load,
    MovePreviewMessage,
    NewGame,
    PreviewMove,
    Save,
    Saved,
    Say,
    ServerMessage,
    SetView,
    parse_client_message,
)

logger = logging.getLogger(__name__)


class WebSocketConnection:
    """Adapts a Starlette `WebSocket` to the `Connection` protocol of `dnd.server.games`."""

    def __init__(self, websocket: WebSocket) -> None:
        self._websocket = websocket

    async def send(self, message: ServerMessage) -> None:
        await self._websocket.send_text(message.model_dump_json())

    async def close(self, code: int, reason: str) -> None:
        await self._websocket.close(code=code, reason=reason)


async def _act(message: ClientMessage, game: Game, connection: WebSocketConnection) -> None:
    """Handle a message that works on the game this socket has joined."""
    match message:
        case Choose(choice=choice, prompt_id=prompt_id):
            game.choose(choice, prompt_id)
        case PreviewMove(to=destination, via=via):
            preview = game.preview_move(destination, via)
            await connection.send(MovePreviewMessage(path=preview.path, feet=preview.feet, provokes=preview.provokes))
        case Say(text=text):
            game.say(text)
        case Save():
            await connection.send(Saved(save=game.save()))
        case SetView(debug=debug):
            game.set_view(debug=debug)


async def _handle(
    message: ClientMessage, registry: GameRegistry, connection: WebSocketConnection, game: Game | None
) -> Game | None:
    """Handle one parsed client message and return the game this socket is joined to afterwards."""
    match message:
        case NewGame(encounter=encounter, seed=seed):
            target = registry.create(encounter, seed)
        case Join(game_id=game_id):
            target = registry.get(game_id)
        case Load(save=save):
            target = registry.load(save)
        case _:
            if game is None:
                raise GameError("no_game", "join or start a game first")
            await _act(message, game, connection)
            return game
    if game is not None:
        game.detach(connection)
    await target.attach(connection)
    return target


def _invalid_frame_error(raw: str | None, error: ValidationError) -> Error:
    """A `load` frame whose save is from another engine version is incompatible, not just invalid."""
    try:
        frame = json.loads(raw or "")
    except ValueError:
        frame = None
    save = frame.get("save") if isinstance(frame, dict) and frame.get("type") == "load" else None
    version = save.get("engine_version") if isinstance(save, dict) else None
    if isinstance(version, str) and version != ENGINE_VERSION:
        return Error(code="incompatible_save", message=f"save is for engine {version}, running engine {ENGINE_VERSION}")
    return Error(code="bad_message", message=f"invalid message: {error.error_count()} errors")


async def _handle_frame(
    raw: str | None, registry: GameRegistry, connection: WebSocketConnection, game: Game | None
) -> Game | None:
    """Answer a bad frame or a refused request with an `Error`; return the game joined afterwards."""
    try:
        if raw is None:
            msg = "messages must be text frames"
            raise GameError("bad_message", msg)  # noqa: TRY301
        return await _handle(parse_client_message(raw), registry, connection, game)
    except ValidationError as error:
        await connection.send(_invalid_frame_error(raw, error))
    except GameError as error:
        await connection.send(Error(code=error.code, message=error.message))
    return game


def _is_closed(websocket: WebSocket) -> bool:
    return WebSocketState.DISCONNECTED in (websocket.application_state, websocket.client_state)


async def _serve_socket(websocket: WebSocket, registry: GameRegistry) -> None:
    await websocket.accept()
    connection = WebSocketConnection(websocket)
    game: Game | None = None
    try:
        while True:
            frame = await websocket.receive()
            if frame["type"] == "websocket.disconnect":
                break
            game = await _handle_frame(frame.get("text"), registry, connection, game)
    except WebSocketDisconnect:
        logger.debug("websocket disconnected", exc_info=True)
    except Exception:
        if _is_closed(websocket):  # Starlette raises RuntimeError for a send on a closed socket, e.g. a replaced one.
            logger.debug("websocket closed", exc_info=True)
        else:
            logger.exception("websocket handler failed")
            await websocket.close(code=1011)
    finally:
        if game is not None:
            game.detach(connection)


POLICY_VIOLATION_CODE = 1008


def create_app(
    registry: GameRegistry, static_dir: Path | None = None, allowed_origins: set[str] | None = None
) -> FastAPI:
    """`allowed_origins` are the browser origins that may open `/ws`; a socket without an `Origin` is always allowed."""
    origins = frozenset(allowed_origins or ())

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:  # noqa: ARG001
        yield
        await registry.close()

    app = FastAPI(lifespan=lifespan)

    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket) -> None:
        # Refuse other web pages in the user's browser; the terminal client sends no Origin.
        origin = websocket.headers.get("origin")
        if origin is not None and origin not in origins:
            await websocket.close(code=POLICY_VIOLATION_CODE)
            return
        await _serve_socket(websocket, registry)

    if static_dir is not None and static_dir.is_dir():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")
    return app
