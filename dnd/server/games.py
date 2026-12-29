"""Games that run in the background and stream hero-filtered steps to at most one attached connection."""

import asyncio
import logging
import secrets
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol
from uuid import uuid4

from dnd.agents import BasicPolicy, Controller, HumanController, NotYourTurn, Planner, PlanReport
from dnd.agents.resolver import (
    Ask,
    Matched,
    NoOptionsError,
    Resolution,
    TextResolver,
    choice_in_options,
    fallback_question,
)
from dnd.agents.wiring import npc_controllers, summon_controller_factory
from dnd.content import Cell, ContentDB
from dnd.engine import IncompatibleSave, SaveFile, new_game, party_events, party_view, preview_move, replay, save_game
from dnd.engine.choices import Choice, IllegalChoice, PendingChoice
from dnd.engine.events import Event
from dnd.engine.heroes import Hero
from dnd.engine.movement import MovePreview
from dnd.engine.setup import check_heroes
from dnd.engine.state import Creature, GameState
from dnd.engine.view import PartyView
from dnd.server.protocol import (
    ChatStatus,
    EntryMessage,
    Error,
    ErrorCode,
    Events,
    EventsEntry,
    Joined,
    Log,
    LogEntry,
    Narration,
    NarrationEntry,
    NpcPlan,
    Prompt,
    QuestionEntry,
    SayEntry,
    ServerMessage,
    Snapshot,
)
from dnd.server.session import Step, run_session

HERO_PARTY = "heroes"
DEFAULT_ENCOUNTER = "wolf_ambush"
REPLACED_CODE = 4000
REPLACED_REASON = "replaced"
CRASHED_MESSAGE = "the game stopped after an internal error"
NO_OPTIONS_MESSAGE = "no option can be offered for that text"

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class NpcHooks:
    """Callbacks a game gives its NPC controllers: a narration line, and a valid plan."""

    on_narration: Callable[[str, str], None]
    on_plan: Callable[[str, PlanReport], None]


NpcFactory = Callable[[GameState, ContentDB, NpcHooks], dict[str, Controller]]


class Connection(Protocol):
    async def send(self, message: ServerMessage) -> None: ...
    async def close(self, code: int, reason: str) -> None: ...


@dataclass(frozen=True)
class LogRecord:
    """One log line in both views. `party` is `None` when the party does not perceive it."""

    party: LogEntry | None
    dm: LogEntry


def _events_record(party: list[Event], dm: list[Event]) -> LogRecord:
    return LogRecord(party=EventsEntry(events=party) if party else None, dm=EventsEntry(events=dm))


class GameError(Exception):
    """A request the game refuses. `code` is the protocol error code."""

    def __init__(self, code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.code: ErrorCode = code
        self.message = message


def _npc_ids(state: GameState) -> list[str]:
    return [creature.id for creature in state.creatures.values() if creature.party != HERO_PARTY]


def basic_npcs(
    state: GameState,
    content: ContentDB,  # noqa: ARG001
    hooks: NpcHooks,  # noqa: ARG001
) -> dict[str, Controller]:
    """`BasicPolicy` for every NPC."""
    return dict.fromkeys(_npc_ids(state), BasicPolicy())


def llm_npcs(planner: Planner) -> NpcFactory:
    """An `NpcController` with `planner` for every NPC, built party by party."""

    def factory(state: GameState, content: ContentDB, hooks: NpcHooks) -> dict[str, Controller]:
        parties = dict.fromkeys(creature.party for creature in state.creatures.values() if creature.party != HERO_PARTY)
        controllers: dict[str, Controller] = {}
        for party in parties:
            controllers |= npc_controllers(
                state, content, party, planner, on_narration=hooks.on_narration, on_plan=hooks.on_plan
            )
        return controllers

    return factory


def _drop(queue: asyncio.Queue[ServerMessage]) -> None:
    """Discard unsent messages, so that nobody waits on this queue."""
    while not queue.empty():
        queue.get_nowait()
        queue.task_done()


class Game:
    """One encounter. Its task drives `run_session`; every send goes through the queue of the attached connection."""

    def __init__(
        self,
        state: GameState,
        content: ContentDB,
        npcs: NpcFactory,
        *,
        resolver: TextResolver,
        log: Sequence[LogRecord] = (),
        debug_view: bool = False,
        allow_dm_view: bool = False,
    ) -> None:
        self.id = uuid4().hex
        self.state = state
        self.log: list[LogRecord] = list(log)
        self.status: Literal["running", "finished", "crashed"] = "running"
        self._debug_view = debug_view
        self._allow_dm_view = allow_dm_view
        self._resolver = resolver
        self._chat_task: asyncio.Task[None] | None = None
        self._content = content
        self._npcs = npcs
        self._human = HumanController(self._on_prompt)
        self._prompt_count = 0
        self._open_prompt: Prompt | None = None
        self._plans: dict[str, NpcPlan] = {}
        self._hooks = NpcHooks(on_narration=self._on_narration, on_plan=self._on_plan)
        self._controllers: dict[str, Controller] = {
            creature.id: self._human for creature in state.creatures.values() if creature.party == HERO_PARTY
        } | npcs(state, content, self._hooks)
        self._controller_for = summon_controller_factory(
            human=self._human, hero_party=HERO_PARTY, npc_for=self._npc_for_summon
        )
        self._settled = asyncio.Event()
        self._connection: Connection | None = None
        self._queue: asyncio.Queue[ServerMessage] | None = None
        self._pump: asyncio.Task[None] | None = None
        self._task: asyncio.Task[None] | None = None

    @property
    def debug_view(self) -> bool:
        return self._debug_view

    def start(self, initial_events: Sequence[Event] = ()) -> None:
        self._task = asyncio.create_task(self._run(initial_events))

    async def attach(self, connection: Connection) -> None:
        old_connection, old_queue, old_pump = self._connection, self._queue, self._pump
        # No await until the new queue is installed: every step lands in the log copy or in a later message.
        queue: asyncio.Queue[ServerMessage] = asyncio.Queue()
        queue.put_nowait(Joined(game_id=self.id))
        queue.put_nowait(self._log_message())
        queue.put_nowait(Snapshot(view=self._view()))
        queue.put_nowait(ChatStatus(busy=self._chat_busy))
        for plan in self._dm_plans():
            queue.put_nowait(plan)
        if self.status == "crashed":
            queue.put_nowait(Error(code="game_crashed", message=CRASHED_MESSAGE))
        if self._open_prompt is not None:
            queue.put_nowait(self._open_prompt)
        self._connection, self._queue = connection, queue
        self._pump = asyncio.create_task(self._send_all(connection, queue))
        if old_connection is None or old_queue is None or old_pump is None:
            return
        old_pump.cancel()
        _drop(old_queue)
        try:
            await old_connection.close(REPLACED_CODE, REPLACED_REASON)
        except Exception:
            logger.warning("closing a replaced connection failed", exc_info=True)

    def detach(self, connection: Connection) -> None:
        if connection is not self._connection or self._queue is None or self._pump is None:
            return
        self._pump.cancel()
        _drop(self._queue)
        self._connection = self._queue = self._pump = None

    def choose(self, choice: Choice, prompt_id: int) -> None:
        if self.status == "finished":
            raise GameError("game_over", "the encounter is over")
        if self.status == "crashed":
            raise GameError("game_crashed", CRASHED_MESSAGE)
        if self._open_prompt is None or self._open_prompt.prompt_id != prompt_id:
            msg = f"prompt {prompt_id} is not the open prompt"
            raise GameError("not_your_turn", msg)
        try:
            self._human.submit(choice)
        except NotYourTurn as error:
            raise GameError("not_your_turn", str(error)) from error
        self._open_prompt = None
        self._settled.clear()

    def preview_move(self, to: Cell, via: list[Cell]) -> MovePreview:
        if self._open_prompt is None or self._open_prompt.pending.kind != "turn":
            raise GameError("not_your_turn", "no hero turn is open")
        try:
            return preview_move(self.state, self._open_prompt.pending.actor, to, via)
        except IllegalChoice as error:
            raise GameError("illegal_choice", str(error)) from error

    def set_view(self, *, debug: bool) -> None:
        """Switch views and resend the log and the snapshot in the new view, behind the messages already queued.

        Switching to the DM view needs `allow_dm_view`; switching back to the party view is always allowed.
        """
        if debug and not self._allow_dm_view:
            raise GameError("dm_view_disabled", "this server does not allow the DM view")
        self._debug_view = debug
        self._send(self._log_message())
        self._send(Snapshot(view=self._view()))
        for plan in self._dm_plans():
            self._send(plan)

    @property
    def _chat_busy(self) -> bool:
        return self._chat_task is not None and not self._chat_task.done()

    def say(self, text: str) -> None:
        """Log the line and, while a hero prompt is open, resolve it in the background into a choice or a question."""
        if self._chat_busy:
            raise GameError("chat_busy", "the last message is still being resolved")
        prompt = self._open_prompt
        self._log_entry(SayEntry(text=text, ignored=prompt is None))
        if prompt is None:
            return
        self._send(ChatStatus(busy=True))
        self._chat_task = asyncio.create_task(self._resolve(text, prompt))

    def save(self) -> SaveFile:
        return save_game(self.state)

    async def settled(self) -> None:
        """Wait until a hero prompt is open or the task has ended, and the attached connection got every message."""
        await self._settled.wait()
        if self._queue is not None:
            await self._queue.join()

    async def close(self) -> None:
        tasks = [task for task in (self._task, self._pump, self._chat_task) if task is not None]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _run(self, initial_events: Sequence[Event]) -> None:
        try:
            await run_session(
                self.state,
                self._controllers,
                self._emit,
                initial_events=initial_events,
                on_illegal=self._on_illegal,
                controller_for=self._controller_for,
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            self.status = "crashed"
            logger.exception("game %s crashed", self.id)
            self._send(Error(code="game_crashed", message=CRASHED_MESSAGE))
        else:
            self.status = "finished"
        finally:
            self._settled.set()

    def _npc_for_summon(self, state: GameState, creature: Creature) -> Controller:
        """The NPC controller of a summon that appeared mid-game, built from the session's current state."""
        return self._npcs(state, self._content, self._hooks)[creature.id]

    def _log_entry(self, entry: LogEntry) -> None:
        self.log.append(LogRecord(party=entry, dm=entry))
        self._send(EntryMessage(entry=entry))

    def _resolver_view(self) -> PartyView:
        """What the resolver sees, whatever the client's view: its questions land in the party log."""
        return party_view(self.state, HERO_PARTY)

    async def _resolve(self, text: str, prompt: Prompt) -> None:
        """Resolve `text` for `prompt`. The result is dropped when `prompt` is no longer the open prompt."""
        try:
            resolution = await self._resolution(text, prompt)
            if resolution is None or self._open_prompt is not prompt:
                return
            if isinstance(resolution, Matched) and not choice_in_options(prompt.pending, resolution.choice):
                logger.warning("the text resolver returned a choice outside the options")
                resolution = fallback_question(self._resolver_view(), prompt.pending)
            match resolution:
                case Matched(choice=choice):
                    try:
                        self.choose(choice, prompt.prompt_id)
                    except GameError:
                        logger.debug("dropped a resolved choice", exc_info=True)
                case Ask(question=question):
                    self._log_entry(QuestionEntry(question=question, prompt_id=prompt.prompt_id))
        except Exception:
            logger.exception("chat resolution failed")
        finally:
            self._send(ChatStatus(busy=False))

    async def _resolution(self, text: str, prompt: Prompt) -> Resolution | None:
        """The resolver's answer; a question on an unexpected failure; `None` after an `Error` when nothing fits."""
        try:
            return await self._resolver.resolve(self._resolver_view(), prompt.pending, text)
        except NoOptionsError:
            pass  # `fallback_question` found nothing to offer: do not retry it
        except Exception:
            logger.exception("the text resolver failed")
            try:
                return fallback_question(self._resolver_view(), prompt.pending)
            except NoOptionsError:
                pass
        logger.warning("no option can be offered for the open prompt")
        if self._open_prompt is prompt:
            self._send(Error(code="illegal_choice", message=NO_OPTIONS_MESSAGE))
        return None

    async def _send_all(self, connection: Connection, queue: asyncio.Queue[ServerMessage]) -> None:
        while True:
            message = await queue.get()
            try:
                await connection.send(message)
            except Exception:
                logger.warning("sending to a connection failed; detaching it", exc_info=True)
                self.detach(connection)
                return
            finally:
                queue.task_done()

    def _send(self, message: ServerMessage) -> None:
        if self._queue is not None:
            self._queue.put_nowait(message)

    def _log_message(self) -> Log:
        entries = (record.dm if self._debug_view else record.party for record in self.log)
        return Log(entries=[entry for entry in entries if entry is not None])

    def _dm_plans(self) -> list[NpcPlan]:
        """The last plan of each NPC in the DM view, and nothing in the party view."""
        return list(self._plans.values()) if self._debug_view else []

    def _view(self) -> PartyView:
        return party_view(self.state, HERO_PARTY, debug=self._debug_view)

    async def _emit(self, step: Step) -> None:
        # No await: the state, the log and the queue change together.
        self.state = step.after
        dm_events = list(step.events)
        events = party_events(step.before, step.after, HERO_PARTY, step.events)
        if dm_events:
            self.log.append(_events_record(events, dm_events))
        if sent := dm_events if self._debug_view else events:
            self._send(Events(events=sent))
        self._send(Snapshot(view=self._view()))

    async def _on_prompt(self, pending: PendingChoice) -> None:
        self._prompt_count += 1
        self._open_prompt = Prompt(prompt_id=self._prompt_count, pending=pending)
        self._send(self._open_prompt)
        self._settled.set()

    async def _on_illegal(self, actor_id: str, choice: Choice, error: IllegalChoice) -> None:  # noqa: ARG002
        # An NPC's error can name what the heroes do not see, and a retry would likely fail again: crash instead.
        if self.state.creatures[actor_id].party != HERO_PARTY:
            raise error
        self._send(Error(code="illegal_choice", message=str(error)))

    def _on_narration(self, actor_id: str, text: str) -> None:
        seen = any(creature.id == actor_id for creature in party_view(self.state, HERO_PARTY).creatures)
        entry = NarrationEntry(actor=actor_id, text=text)
        self.log.append(LogRecord(party=entry if seen else None, dm=entry))
        if seen or self._debug_view:
            self._send(Narration(actor=actor_id, text=text))

    def _on_plan(self, actor_id: str, report: PlanReport) -> None:
        # Not logged: a plan can name creatures the heroes do not see.
        plan = NpcPlan(actor=actor_id, plan=report.plan, latency_s=report.latency_s)
        self._plans[actor_id] = plan
        if self._debug_view:
            self._send(plan)


class GameRegistry:
    """All games of this server process, by id."""

    def __init__(
        self,
        content: ContentDB,
        npcs: NpcFactory,
        *,
        resolver: TextResolver,
        debug_view: bool = False,
        allow_dm_view: bool = False,
    ) -> None:
        self.content = content
        self._npcs = npcs
        self._resolver = resolver
        self._debug_view = debug_view
        self._allow_dm_view = allow_dm_view
        self._games: dict[str, Game] = {}

    @property
    def allow_dm_view(self) -> bool:
        return self._allow_dm_view

    def create(
        self, encounter: str | None = None, seed: int | None = None, *, heroes: Sequence[Hero] | None = None
    ) -> Game:
        """Start a game. With `heroes` they play the `HERO_PARTY` of the encounter."""
        chosen_encounter = encounter or DEFAULT_ENCOUNTER
        if chosen_encounter not in self.content.encounters:
            raise GameError("bad_message", f"unknown encounter {chosen_encounter}")
        chosen_seed = secrets.randbelow(2**31) if seed is None else seed
        hero_party = HERO_PARTY if heroes is not None else None
        try:
            check_heroes(self.content, self.content.encounters[chosen_encounter], heroes, hero_party)
        except ValueError as error:
            raise GameError("bad_message", str(error)) from error
        state, events = new_game(self.content, chosen_encounter, chosen_seed, heroes=heroes, hero_party=hero_party)
        return self._start(state, [], events)

    def load(self, save: SaveFile) -> Game:
        if save.encounter not in self.content.encounters:
            msg = f"save is for unknown encounter {save.encounter}"
            raise GameError("incompatible_save", msg)
        try:
            check_heroes(self.content, self.content.encounters[save.encounter], save.heroes, save.hero_party)
        except ValueError as error:
            raise GameError("incompatible_save", str(error)) from error
        log: list[LogRecord] = []
        try:
            for step in replay(save, self.content):
                if step.events:
                    events = party_events(step.before, step.after, HERO_PARTY, step.events)
                    log.append(_events_record(events, list(step.events)))
                state = step.after
        except (IncompatibleSave, IllegalChoice) as error:
            raise GameError("incompatible_save", str(error)) from error
        return self._start(state, log, ())

    def get(self, game_id: str) -> Game:
        try:
            return self._games[game_id]
        except KeyError:
            msg = f"no game with id {game_id}"
            raise GameError("no_game", msg) from None

    async def close(self) -> None:
        """Stop every game task, for server shutdown."""
        for game in self._games.values():
            await game.close()

    def _start(self, state: GameState, log: list[LogRecord], initial_events: Sequence[Event]) -> Game:
        game = Game(
            state,
            self.content,
            self._npcs,
            resolver=self._resolver,
            log=log,
            debug_view=self._debug_view,
            allow_dm_view=self._allow_dm_view,
        )
        self._games[game.id] = game
        game.start(initial_events)
        return game
