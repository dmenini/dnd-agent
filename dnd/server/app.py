"""FastAPI app: one WebSocket endpoint that drives games from `GameRegistry`."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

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
        case Choose(choice=choice):
            game.choose(choice)
        case PreviewMove(to=destination, via=via):
            preview = game.preview_move(destination, via)
            await connection.send(MovePreviewMessage(path=preview.path, feet=preview.feet, provokes=preview.provokes))
        case Say(text=text):
            game.say(text)
        case Save():
            await connection.send(Saved(save=game.save()))


async def _handle(
    message: ClientMessage, registry: GameRegistry, connection: WebSocketConnection, game: Game | None
) -> Game | None:
    """Handle one parsed client message and return the game this socket is joined to afterwards."""
    match message:
        case NewGame(encounter=encounter, seed=seed):
            if encounter is not None and encounter not in registry.content.encounters:
                msg = f"unknown encounter {encounter}"
                raise GameError("bad_message", msg)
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


async def _serve_socket(websocket: WebSocket, registry: GameRegistry) -> None:
    await websocket.accept()
    connection = WebSocketConnection(websocket)
    game: Game | None = None
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                game = await _handle(parse_client_message(raw), registry, connection, game)
            except ValidationError as error:
                await connection.send(
                    Error(code="bad_message", message=f"invalid message: {error.error_count()} errors")
                )
            except GameError as error:
                await connection.send(Error(code=error.code, message=error.message))
    except (WebSocketDisconnect, RuntimeError):
        logger.debug("websocket closed", exc_info=True)
    finally:
        if game is not None:
            game.detach(connection)


def create_app(registry: GameRegistry, static_dir: Path | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:  # noqa: ARG001
        yield
        await registry.close()

    app = FastAPI(lifespan=lifespan)

    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket) -> None:
        await _serve_socket(websocket, registry)

    if static_dir is not None and static_dir.is_dir():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")
    return app
