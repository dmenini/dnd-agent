"""FastAPI app: one WebSocket endpoint that drives games from `GameRegistry`."""

import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from starlette.websockets import WebSocketState

from dnd.agents.dm.brain import DmBrain
from dnd.engine.creation import IllegalAnswer
from dnd.engine.saves import ENGINE_VERSION
from dnd.server.campaigns import MAX_PARTY, CampaignError, CampaignRegistry
from dnd.server.creation import CreationSession
from dnd.server.games import Game, GameError, GameRegistry
from dnd.server.protocol import (
    CampaignLoad,
    CampaignLoaded,
    CampaignSave,
    CampaignSaved,
    Choose,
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
    TryFight,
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


TRY_FIGHT_ENCOUNTER = "wolf_ambush"


@dataclass
class _Slots:
    """What one socket has open: a game and a creation session, independent of each other."""

    game: Game | None = None
    creation: CreationSession | None = None


@dataclass(frozen=True)
class _Services:
    registry: GameRegistry
    campaigns: CampaignRegistry
    brain: DmBrain | None


def _open_creation(slots: _Slots) -> CreationSession:
    if slots.creation is None:
        raise GameError("no_creation", "start a creation session first")
    return slots.creation


async def _send_state(connection: WebSocketConnection, session: CreationSession) -> None:
    await connection.send(CreationState(view=session.view()))


async def _send_added(connection: WebSocketConnection, session: CreationSession) -> None:
    for campaign_id, hero in session.drain_added():
        await connection.send(HeroAdded(campaign_id=campaign_id, hero=hero))


async def _create(message: ClientMessage, services: _Services, connection: WebSocketConnection, slots: _Slots) -> None:
    """Handle a creation or campaign message."""
    match message:
        case CreationStart(campaign_id=campaign_id):
            if campaign_id is not None and len(services.campaigns.get(campaign_id).heroes) >= MAX_PARTY:
                raise CampaignError("party_full", f"a party has at most {MAX_PARTY} heroes")
            if slots.creation is not None:
                slots.creation.close()
            slots.creation = CreationSession(
                services.campaigns.content, services.campaigns, services.brain, campaign_id
            )
            await _send_state(connection, slots.creation)
        case CreationAnswerMessage(answer=reply):
            session = _open_creation(slots)
            session.choose(reply)
            await _send_state(connection, session)
        case CreationBack():
            session = _open_creation(slots)
            session.back()
            await _send_state(connection, session)
        case CreationSay(text=text):
            session = _open_creation(slots)
            _, reply_text = await session.say(text)
            await connection.send(CreationReply(text=reply_text))
            await _send_added(connection, session)
            await _send_state(connection, session)
        case CreationConfirm():
            session = _open_creation(slots)
            session.confirm()
            await _send_added(connection, session)
            await _send_state(connection, session)
        case _:
            await _campaign(message, services, connection, slots)


async def _campaign(
    message: ClientMessage, services: _Services, connection: WebSocketConnection, slots: _Slots
) -> None:
    """Handle a campaign file message."""
    match message:
        case CampaignSave():
            session = _open_creation(slots)
            if session.campaign_id is None:
                raise GameError("no_campaign", "this session has no heroes yet")
            await connection.send(
                CampaignSaved(campaign_id=session.campaign_id, campaign=services.campaigns.get(session.campaign_id))
            )
        case CampaignLoad(campaign=campaign):
            await connection.send(CampaignLoaded(campaign_id=services.campaigns.load(campaign)))


def _is_creation_message(message: ClientMessage) -> bool:
    return isinstance(
        message,
        CreationStart
        | CreationAnswerMessage
        | CreationBack
        | CreationSay
        | CreationConfirm
        | CampaignSave
        | CampaignLoad,
    )


async def _handle(message: ClientMessage, services: _Services, connection: WebSocketConnection, slots: _Slots) -> None:
    """Handle one parsed client message; the socket's game or creation session may change."""
    registry = services.registry
    match message:
        case NewGame(encounter=encounter, seed=seed):
            target = registry.create(encounter, seed)
        case Join(game_id=game_id):
            target = registry.get(game_id)
        case Load(save=save):
            target = registry.load(save)
        case TryFight(campaign_id=campaign_id, seed=seed):
            if not registry.allow_dm_view:
                raise GameError("dev_only", "try a fight needs a server started with --allow-dm-view")
            heroes = services.campaigns.get(campaign_id).heroes
            target = registry.create(TRY_FIGHT_ENCOUNTER, seed, heroes=heroes)
        case _ if _is_creation_message(message):
            await _create(message, services, connection, slots)
            return
        case _:
            if slots.game is None:
                raise GameError("no_game", "join or start a game first")
            await _act(message, slots.game, connection)
            return
    if slots.game is not None:
        slots.game.detach(connection)
    slots.game = target
    await target.attach(connection)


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


async def _handle_frame(raw: str | None, services: _Services, connection: WebSocketConnection, slots: _Slots) -> None:
    """Answer a bad frame or a refused request with an `Error`."""
    try:
        if raw is None:
            msg = "messages must be text frames"
            raise GameError("bad_message", msg)  # noqa: TRY301
        await _handle(parse_client_message(raw), services, connection, slots)
    except ValidationError as error:
        await connection.send(_invalid_frame_error(raw, error))
    except GameError as error:
        await connection.send(Error(code=error.code, message=error.message))
    except CampaignError as error:
        await connection.send(Error(code=error.code, message=error.message))
    except IllegalAnswer as error:
        await connection.send(Error(code="illegal_answer", message=str(error)))


def _is_closed(websocket: WebSocket) -> bool:
    return WebSocketState.DISCONNECTED in (websocket.application_state, websocket.client_state)


async def _serve_socket(websocket: WebSocket, services: _Services) -> None:
    await websocket.accept()
    connection = WebSocketConnection(websocket)
    slots = _Slots()
    try:
        while True:
            frame = await websocket.receive()
            if frame["type"] == "websocket.disconnect":
                break
            await _handle_frame(frame.get("text"), services, connection, slots)
    except WebSocketDisconnect:
        logger.debug("websocket disconnected", exc_info=True)
    except Exception:
        if _is_closed(websocket):  # Starlette raises RuntimeError for a send on a closed socket, e.g. a replaced one.
            logger.debug("websocket closed", exc_info=True)
        else:
            logger.exception("websocket handler failed")
            await websocket.close(code=1011)
    finally:
        if slots.game is not None:
            slots.game.detach(connection)
        if slots.creation is not None:
            slots.creation.close()


POLICY_VIOLATION_CODE = 1008


def create_app(
    registry: GameRegistry,
    static_dir: Path | None = None,
    allowed_origins: set[str] | None = None,
    *,
    campaigns: CampaignRegistry | None = None,
    brain: DmBrain | None = None,
) -> FastAPI:
    """`allowed_origins` are the browser origins that may open `/ws`; a socket without an `Origin` is always allowed.

    `brain` is the DM agent of the creation sessions; with none they answer with fixed text.
    """
    origins = frozenset(allowed_origins or ())
    services = _Services(registry, campaigns or CampaignRegistry(registry.content), brain)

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
        await _serve_socket(websocket, services)

    if static_dir is not None and static_dir.is_dir():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")
    return app
