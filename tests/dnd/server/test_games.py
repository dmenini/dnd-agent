import asyncio
import logging
from collections.abc import AsyncIterator, Callable

import pytest
import pytest_asyncio
from pytest_mock import MockerFixture

from dnd.agents import BasicPolicy, Controller, NpcController, PlanReport, ScriptedController, TurnPlan
from dnd.agents.plan import EndTurnStep
from dnd.agents.resolver import Answer, Ask, Matched, NoOptionsError, Question, Resolution, TextResolver
from dnd.content import ContentDB
from dnd.engine import apply, new_game, party_events, party_view, preview_move, replay
from dnd.engine.choices import AttackChoice, CastChoice, Choice, MoveChoice, MoveOption, PendingChoice, SimpleChoice
from dnd.engine.events import AttackRolled, DamageDealt, Event
from dnd.engine.heroes import Hero
from dnd.engine.saves import ENGINE_VERSION, SaveFile
from dnd.engine.state import GameState
from dnd.engine.view import PartyView
from dnd.server.games import HERO_PARTY, Game, GameError, GameRegistry, NpcFactory, NpcHooks, basic_npcs, llm_npcs
from dnd.server.protocol import (
    ChatStatus,
    EntryMessage,
    Error,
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
from tests.dnd.conftest import SPELL_ID, Summoner

_NO_HOOKS = NpcHooks(on_narration=lambda actor_id, text: None, on_plan=lambda actor_id, report: None)
SEED = 6  # wolf_ambush: four raiders act before the first hero
HERO_IDS = {"aria", "bram"}
END_TURN = SimpleChoice(type="end_turn")
# The wall hides the lurker at (4, 3) from the hero at (1, 1); the biter stands next to the hero.
FOG_ROWS = ["#######", "#.....#", "#.###.#", "#.....#", "#######"]
FOG_MEMBERS = [
    ("heroes", "aria", "character", "aria", (1, 1)),
    ("raiders", "biter", "monster", "wolf", (2, 1)),
    ("raiders", "lurker", "monster", "wolf", (4, 3)),
]
OPEN_ROWS = ["#######", "#.....#", "#.....#", "#######"]

RegistryMaker = Callable[..., GameRegistry]


class FakeConnection:
    def __init__(self) -> None:
        self.messages: list[ServerMessage] = []
        self.closed: tuple[int, str] | None = None

    async def send(self, message: ServerMessage) -> None:
        self.messages.append(message)

    async def close(self, code: int, reason: str) -> None:
        self.closed = (code, reason)


class BrokenConnection(FakeConnection):
    async def send(self, message: ServerMessage) -> None:
        msg = "socket is gone"
        raise ConnectionError(msg)


class NarratingController:
    """Says a line through `on_narration` before each choice of the wrapped controller."""

    def __init__(self, actor_id: str, inner: Controller, on_narration: Callable[[str, str], None]) -> None:
        self._actor_id = actor_id
        self._inner = inner
        self._on_narration = on_narration

    async def choose(self, view: PartyView, pending: PendingChoice) -> Choice:
        self._on_narration(self._actor_id, f"{self._actor_id} growls")
        return await self._inner.choose(view, pending)


class PlanningController:
    """Reports a numbered plan through `on_plan` before each choice of the wrapped controller."""

    def __init__(self, actor_id: str, inner: Controller, on_plan: Callable[[str, PlanReport], None]) -> None:
        self._actor_id = actor_id
        self._inner = inner
        self._on_plan = on_plan
        self.reports: list[PlanReport] = []

    async def choose(self, view: PartyView, pending: PendingChoice) -> Choice:
        report = PlanReport(
            plan=TurnPlan(steps=[], narration=f"{self._actor_id} plan {len(self.reports)}"), latency_s=0.5
        )
        self.reports.append(report)
        self._on_plan(self._actor_id, report)
        return await self._inner.choose(view, pending)


class GatedController:
    """Waits at its first choice until the test opens the gate."""

    def __init__(self) -> None:
        self.reached = asyncio.Event()
        self.gate = asyncio.Event()
        self._policy = BasicPolicy()

    async def choose(self, view: PartyView, pending: PendingChoice) -> Choice:
        self.reached.set()
        await self.gate.wait()
        return await self._policy.choose(view, pending)


class RecordingController:
    """Keeps every view it is asked to choose from, and ends its turn."""

    def __init__(self) -> None:
        self.views: list[PartyView] = []

    async def choose(self, view: PartyView, pending: PendingChoice) -> Choice:
        self.views.append(view)
        return END_TURN


class CrashingController:
    async def choose(self, view: PartyView, pending: PendingChoice) -> Choice:
        msg = "boom"
        raise RuntimeError(msg)


class FakeResolver:
    """Returns `result`, or raises it when it is an exception. With `gated`, waits for the test at each call."""

    def __init__(self, result: Resolution | Exception, *, gated: bool = False) -> None:
        self.result = result
        self.views: list[PartyView] = []
        self.reached = asyncio.Event()
        self.gate = asyncio.Event()
        if not gated:
            self.gate.set()

    async def resolve(self, view: PartyView, pending: PendingChoice, text: str) -> Resolution:
        self.views.append(view)
        self.reached.set()
        await self.gate.wait()
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class FakePlanner:
    async def plan(self, brief: str) -> TurnPlan:
        return TurnPlan(steps=[], narration="")


class ConstantPlanner:
    def __init__(self, plan: TurnPlan) -> None:
        self._plan = plan

    async def plan(self, brief: str) -> TurnPlan:
        return self._plan


def _npc_ids(state: GameState) -> list[str]:
    return [creature.id for creature in state.creatures.values() if creature.party != HERO_PARTY]


def _factory(build: Callable[[str, NpcHooks], Controller]) -> NpcFactory:
    def factory(state: GameState, content: ContentDB, hooks: NpcHooks) -> dict[str, Controller]:
        return {creature_id: build(creature_id, hooks) for creature_id in _npc_ids(state)}

    return factory


def _fog_npcs(state: GameState, content: ContentDB, hooks: NpcHooks) -> dict[str, Controller]:
    return {
        "biter": NarratingController("biter", BasicPolicy(), hooks.on_narration),
        "lurker": NarratingController("lurker", ScriptedController([END_TURN] * 50), hooks.on_narration),
    }


def _planning_fog_npcs() -> tuple[NpcFactory, dict[str, PlanningController]]:
    """A fog arena factory whose NPCs report plans, and the controllers it builds, by actor id."""
    planners: dict[str, PlanningController] = {}

    def factory(state: GameState, content: ContentDB, hooks: NpcHooks) -> dict[str, Controller]:
        planners["biter"] = PlanningController("biter", BasicPolicy(), hooks.on_plan)
        planners["lurker"] = PlanningController("lurker", ScriptedController([END_TURN] * 50), hooks.on_plan)
        return dict(planners)

    return factory, planners


def _sent_plans(messages: list[ServerMessage]) -> list[NpcPlan]:
    return [message for message in messages if isinstance(message, NpcPlan)]


def _last_plans(planners: dict[str, PlanningController]) -> dict[str, TurnPlan]:
    return {actor_id: planner.reports[-1].plan for actor_id, planner in planners.items()}


@pytest_asyncio.fixture
async def make_registry(content: ContentDB, keyword_resolver: TextResolver) -> AsyncIterator[RegistryMaker]:
    made: list[GameRegistry] = []

    def build(
        npcs: NpcFactory = basic_npcs,
        game_content: ContentDB | None = None,
        *,
        debug_view: bool = False,
        allow_dm_view: bool = True,
        resolver: TextResolver = keyword_resolver,
    ) -> GameRegistry:
        registry = GameRegistry(
            game_content or content, npcs, resolver=resolver, debug_view=debug_view, allow_dm_view=allow_dm_view
        )
        made.append(registry)
        return registry

    yield build
    for registry in made:
        await registry.close()


def _prompt(connection: FakeConnection) -> PendingChoice:
    last = connection.messages[-1]
    assert isinstance(last, Prompt)
    return last.pending


def _choose(game: Game, choice: Choice = END_TURN) -> None:
    """Answer the open prompt, or send a choice with no valid prompt id when none is open."""
    prompt = game._open_prompt
    game.choose(choice, -1 if prompt is None else prompt.prompt_id)


def _hero_steps(game: Game, content: ContentDB) -> list[list[Event]]:
    """The non-empty hero events of every step, recomputed from the save."""
    steps = (party_events(step.before, step.after, HERO_PARTY, step.events) for step in replay(game.save(), content))
    return [events for events in steps if events]


def _raw_steps(game: Game, content: ContentDB) -> list[list[Event]]:
    """The non-empty raw events of every step, recomputed from the save."""
    return [list(step.events) for step in replay(game.save(), content) if step.events]


def _sent_events(connection: FakeConnection) -> list[list[Event]]:
    return [message.events for message in connection.messages if isinstance(message, Events)]


def _party_log(game: Game) -> list[LogEntry]:
    return [record.party for record in game.log if record.party is not None]


def _dm_log(game: Game) -> list[LogEntry]:
    return [record.dm for record in game.log]


def _last[T: ServerMessage](connection: FakeConnection, kind: type[T]) -> T:
    return next(message for message in reversed(connection.messages) if isinstance(message, kind))


async def _fog_game(
    make_registry: RegistryMaker, fog_content: ContentDB, connection: FakeConnection, npcs: NpcFactory = _fog_npcs
) -> Game:
    """A fog arena game, attached to `connection`, after three hero turns."""
    game = make_registry(npcs, fog_content).create(encounter="arena", seed=SEED)
    await game.attach(connection)
    for _ in range(3):
        await game.settled()
        _choose(game)
    await game.settled()
    return game


@pytest.mark.asyncio
async def test_new_game_runs_npcs_until_first_hero_prompt(make_registry: RegistryMaker) -> None:
    game = make_registry().create(seed=SEED)
    connection = FakeConnection()
    await game.attach(connection)
    await game.settled()
    assert _prompt(connection).actor == "bram"
    assert _prompt(connection).kind == "turn"
    assert len(game.state.history) >= 4
    assert game.status == "running"


@pytest.mark.asyncio
async def test_events_are_party_filtered(make_registry: RegistryMaker, arena_content: Callable[..., ContentDB]) -> None:
    fog_content = arena_content(FOG_ROWS, FOG_MEMBERS)
    game = make_registry(_fog_npcs, fog_content).create(encounter="arena", seed=SEED)
    connection = FakeConnection()
    await game.attach(connection)
    for _ in range(3):
        await game.settled()
        _choose(game)
    await game.settled()
    sent = _sent_events(connection)
    flat = [event for events in sent for event in events]
    assert any(isinstance(event, AttackRolled) and event.actor == "biter" for event in flat)
    assert all(event.total is None for event in flat if isinstance(event, AttackRolled) and event.actor != "aria")
    assert all(event.raw_amount is None for event in flat if isinstance(event, DamageDealt) and event.source != "aria")
    assert not any("lurker" in message.model_dump_json() for message in connection.messages)
    assert sent == _hero_steps(game, fog_content)


@pytest.mark.asyncio
async def test_hidden_npc_narration_is_dropped(
    make_registry: RegistryMaker, arena_content: Callable[..., ContentDB]
) -> None:
    game = make_registry(_fog_npcs, arena_content(FOG_ROWS, FOG_MEMBERS)).create(encounter="arena", seed=SEED)
    connection = FakeConnection()
    await game.attach(connection)
    for _ in range(3):
        await game.settled()
        _choose(game)
    await game.settled()
    narrations = [message for message in connection.messages if isinstance(message, Narration)]
    assert narrations
    assert {message.actor for message in narrations} == {"biter"}
    assert {entry.actor for entry in _party_log(game) if isinstance(entry, NarrationEntry)} == {"biter"}


@pytest.mark.asyncio
async def test_visible_npc_narration_is_sent_and_logged(make_registry: RegistryMaker) -> None:
    game = make_registry(
        _factory(lambda actor_id, hooks: NarratingController(actor_id, BasicPolicy(), hooks.on_narration))
    ).create(seed=SEED)
    connection = FakeConnection()
    await game.attach(connection)
    await game.settled()
    narrations = [message for message in connection.messages if isinstance(message, Narration)]
    # wolf_2 acts too, but out of the heroes' sight.
    assert list(dict.fromkeys(message.actor for message in narrations)) == ["wolf_1", "bandit_1", "bandit_2"]
    logged = [entry for entry in _party_log(game) if isinstance(entry, NarrationEntry)]
    assert [(entry.actor, entry.text) for entry in logged] == [(message.actor, message.text) for message in narrations]


@pytest.mark.asyncio
async def test_debug_view_sends_hidden_narration(
    make_registry: RegistryMaker, arena_content: Callable[..., ContentDB]
) -> None:
    registry = make_registry(_fog_npcs, arena_content(FOG_ROWS, FOG_MEMBERS), debug_view=True)
    game = registry.create(encounter="arena", seed=SEED)
    for _ in range(3):
        await game.settled()
        _choose(game)
    await game.settled()
    assert {entry.actor for entry in _dm_log(game) if isinstance(entry, NarrationEntry)} == {"biter", "lurker"}


@pytest.mark.asyncio
async def test_debug_view_does_not_reach_npcs(
    make_registry: RegistryMaker, arena_content: Callable[..., ContentDB]
) -> None:
    recorder = RecordingController()
    registry = make_registry(
        _factory(lambda actor_id, hooks: recorder), arena_content(FOG_ROWS, FOG_MEMBERS), debug_view=True
    )
    game = registry.create(encounter="arena", seed=SEED)
    await game.settled()
    assert recorder.views
    heroes = [creature for view in recorder.views for creature in view.creatures if creature.party == HERO_PARTY]
    assert heroes
    assert all(creature.details is None for creature in heroes)


@pytest.mark.asyncio
async def test_attach_sends_join_messages_in_order(make_registry: RegistryMaker) -> None:
    game = make_registry().create(seed=SEED)
    await game.settled()
    connection = FakeConnection()
    await game.attach(connection)
    await game.settled()
    assert [message.type for message in connection.messages] == ["joined", "log", "snapshot", "chat_status", "prompt"]
    joined, log, snapshot, _, prompt = connection.messages
    assert isinstance(joined, Joined)
    assert joined.game_id == game.id
    assert isinstance(log, Log)
    assert log.entries == _party_log(game)
    assert isinstance(snapshot, Snapshot)
    assert snapshot.view == party_view(game.state, HERO_PARTY)
    assert isinstance(prompt, Prompt)
    assert prompt.pending == game.state.pending
    assert prompt == game._open_prompt


@pytest.mark.asyncio
async def test_attach_replaces_old_connection(make_registry: RegistryMaker) -> None:
    game = make_registry().create(seed=SEED)
    old, new = FakeConnection(), FakeConnection()
    await game.attach(old)
    await game.settled()
    await game.attach(new)
    received = len(old.messages)
    _choose(game)
    await game.settled()
    assert old.closed == (4000, "replaced")
    assert len(old.messages) == received
    assert new.closed is None
    assert _prompt(new).actor == "aria"


@pytest.mark.asyncio
async def test_detached_game_keeps_playing_npc_turns(make_registry: RegistryMaker) -> None:
    game = make_registry().create(seed=SEED)
    first = FakeConnection()
    await game.attach(first)
    await game.settled()
    game.detach(first)
    choices_before = len(game.state.history)
    _choose(game)
    await game.settled()
    _choose(game)
    await game.settled()
    assert game.state.round == 2
    assert len(game.state.history) > choices_before + 2
    first_log = first.messages[1]
    assert isinstance(first_log, Log)
    second = FakeConnection()
    await game.attach(second)
    await game.settled()
    second_log = second.messages[1]
    assert isinstance(second_log, Log)
    assert second_log.entries == _party_log(game)
    assert len(second_log.entries) > len(first_log.entries)


@pytest.mark.asyncio
async def test_detach_of_replaced_connection_is_ignored(make_registry: RegistryMaker) -> None:
    game = make_registry().create(seed=SEED)
    old, new = FakeConnection(), FakeConnection()
    await game.attach(old)
    await game.attach(new)
    game.detach(old)
    await game.settled()
    assert _prompt(new).actor == "bram"


@pytest.mark.asyncio
async def test_failed_send_detaches_connection(make_registry: RegistryMaker) -> None:
    game = make_registry().create(seed=SEED)
    await game.attach(BrokenConnection())
    await game.settled()
    _choose(game)
    await game.settled()
    connection = FakeConnection()
    await game.attach(connection)
    await game.settled()
    assert connection.closed is None
    assert _prompt(connection).actor == "aria"


@pytest.mark.asyncio
async def test_join_mid_game_sees_log_then_new_steps_in_order(make_registry: RegistryMaker) -> None:
    gated = GatedController()
    policy = BasicPolicy()

    def npcs(state: GameState, content: ContentDB, hooks: NpcHooks) -> dict[str, Controller]:
        controllers: dict[str, Controller] = dict.fromkeys(_npc_ids(state), policy)
        return controllers | {"bandit_2": gated}

    registry = make_registry(npcs)
    game = registry.create(seed=SEED)
    await game.attach(FakeConnection())
    await gated.reached.wait()
    connection = FakeConnection()
    await game.attach(connection)
    gated.gate.set()
    await game.settled()
    log = connection.messages[1]
    assert isinstance(log, Log)
    logged = [entry.events for entry in log.entries if isinstance(entry, EventsEntry)]
    assert logged
    assert logged + _sent_events(connection) == _hero_steps(game, registry.content)


@pytest.mark.asyncio
async def test_choose_without_open_prompt_is_not_your_turn(make_registry: RegistryMaker) -> None:
    game = make_registry().create(seed=SEED)
    initial = game.state
    with pytest.raises(GameError) as early:
        game.choose(END_TURN, 0)
    assert early.value.code == "not_your_turn"
    assert game.state is initial
    await game.settled()
    bram_prompt = game._open_prompt
    assert bram_prompt is not None
    game.choose(END_TURN, bram_prompt.prompt_id)
    with pytest.raises(GameError) as twice:
        game.choose(END_TURN, bram_prompt.prompt_id)
    assert twice.value.code == "not_your_turn"
    await game.settled()
    assert game.state.pending is not None
    assert game.state.pending.actor == "aria"
    with pytest.raises(GameError) as stale:
        game.choose(END_TURN, bram_prompt.prompt_id)
    assert stale.value.code == "not_your_turn"
    assert game.state.pending.actor == "aria"


@pytest.mark.asyncio
async def test_illegal_choice_sends_error_and_reprompts(make_registry: RegistryMaker) -> None:
    game = make_registry().create(seed=SEED)
    connection = FakeConnection()
    await game.attach(connection)
    await game.settled()
    pending = _prompt(connection)
    first = connection.messages[-1]
    assert isinstance(first, Prompt)
    state = game.state
    _choose(game, AttackChoice(attack="longsword", target="nobody"))
    await game.settled()
    error, prompt = connection.messages[-2:]
    assert isinstance(error, Error)
    assert error.code == "illegal_choice"
    assert isinstance(prompt, Prompt)
    assert prompt.pending == pending
    assert prompt.prompt_id > first.prompt_id
    assert game.state is state


@pytest.mark.asyncio
async def test_illegal_npc_choice_crashes_without_telling_the_client(
    make_registry: RegistryMaker, caplog: pytest.LogCaptureFixture
) -> None:
    illegal = AttackChoice(attack="bite", target="nobody")
    game = make_registry(_factory(lambda actor_id, say: ScriptedController([illegal] * 3))).create(seed=SEED)
    connection = FakeConnection()
    await game.attach(connection)
    with caplog.at_level(logging.ERROR):
        await game.settled()
    assert game.status == "crashed"
    errors = [message for message in connection.messages if isinstance(message, Error)]
    assert [error.code for error in errors] == ["game_crashed"]
    assert any(record.exc_info for record in caplog.records)


@pytest.mark.asyncio
async def test_reaction_waits_for_human(make_registry: RegistryMaker, arena_content: Callable[..., ContentDB]) -> None:
    members = [("heroes", "aria", "character", "aria", (1, 1)), ("raiders", "runner", "monster", "wolf", (2, 1))]
    runner = _factory(lambda actor_id, say: ScriptedController([MoveChoice(to=(5, 2)), END_TURN]))
    game = make_registry(runner, arena_content(OPEN_ROWS, members)).create(encounter="arena", seed=SEED)
    await game.settled()
    if game.state.pending is not None and game.state.pending.actor == "aria":
        _choose(game)
        await game.settled()
    connection = FakeConnection()
    await game.attach(connection)
    await game.settled()
    prompt = _prompt(connection)
    assert prompt.kind == "reaction"
    assert prompt.actor == "aria"
    assert game.state.creatures["runner"].position == (2, 1)


@pytest.mark.asyncio
async def test_preview_move_matches_engine(make_registry: RegistryMaker) -> None:
    game = make_registry().create(seed=SEED)
    connection = FakeConnection()
    await game.attach(connection)
    await game.settled()
    pending = _prompt(connection)
    move = next(option for option in pending.options if isinstance(option, MoveOption))
    x, y = (int(part) for part in max(move.reachable, key=move.reachable.__getitem__).split(","))
    assert game.preview_move((x, y), []) == preview_move(game.state, pending.actor, (x, y), [])


@pytest.mark.asyncio
async def test_preview_move_out_of_reach_is_illegal_choice(make_registry: RegistryMaker) -> None:
    game = make_registry().create(seed=SEED)
    await game.settled()
    with pytest.raises(GameError) as error:
        game.preview_move((0, 0), [])
    assert error.value.code == "illegal_choice"


@pytest.mark.asyncio
async def test_preview_move_off_turn_is_not_your_turn(make_registry: RegistryMaker) -> None:
    game = make_registry().create(seed=SEED)
    with pytest.raises(GameError) as error:
        game.preview_move((2, 4), [])
    assert error.value.code == "not_your_turn"


@pytest.mark.asyncio
async def test_finished_game_refuses_choose(
    make_registry: RegistryMaker, arena_content: Callable[..., ContentDB]
) -> None:
    members = [FOG_MEMBERS[0], FOG_MEMBERS[2]]
    lurker = _factory(lambda actor_id, say: ScriptedController([END_TURN] * 10))
    game = make_registry(lurker, arena_content(FOG_ROWS, members, disengage_after_rounds=1)).create(
        encounter="arena", seed=SEED
    )
    for _ in range(5):
        await game.settled()
        if game.status != "running":
            break
        _choose(game)
    assert game.status == "finished"
    assert game.state.outcome is not None
    with pytest.raises(GameError) as error:
        _choose(game)
    assert error.value.code == "game_over"


@pytest.mark.asyncio
async def test_crash_is_reported(make_registry: RegistryMaker, caplog: pytest.LogCaptureFixture) -> None:
    game = make_registry(_factory(lambda actor_id, hooks: CrashingController())).create(seed=SEED)
    connection = FakeConnection()
    await game.attach(connection)
    with caplog.at_level(logging.ERROR):
        await game.settled()
    assert game.status == "crashed"
    last = connection.messages[-1]
    assert isinstance(last, Error)
    assert last.code == "game_crashed"
    assert any(record.exc_info for record in caplog.records)
    with pytest.raises(GameError) as error:
        _choose(game)
    assert error.value.code == "game_crashed"


@pytest.mark.asyncio
async def test_save_and_load_rebuild_log(make_registry: RegistryMaker) -> None:
    registry = make_registry()
    game = registry.create(seed=SEED)
    for _ in range(3):
        await game.settled()
        _choose(game)
    await game.settled()
    loaded = registry.load(game.save())
    assert loaded.id != game.id
    assert registry.get(loaded.id) is loaded
    assert loaded.log == game.log
    assert loaded.state.model_dump() == game.state.model_dump()
    connection = FakeConnection()
    await loaded.attach(connection)
    await loaded.settled()
    assert _prompt(connection) == game.state.pending


@pytest.mark.asyncio
async def test_load_incompatible_save(make_registry: RegistryMaker) -> None:
    registry = make_registry()
    game = registry.create(seed=SEED)
    save = game.save().model_copy(update={"engine_version": "0.0.0"})
    with pytest.raises(GameError) as error:
        registry.load(save)
    assert error.value.code == "incompatible_save"


@pytest.mark.asyncio
async def test_load_unknown_encounter_is_incompatible(make_registry: RegistryMaker) -> None:
    registry = make_registry()
    save = registry.create(seed=SEED).save().model_copy(update={"encounter": "nope"})
    with pytest.raises(GameError) as error:
        registry.load(save)
    assert error.value.code == "incompatible_save"


@pytest.mark.asyncio
async def test_create_unknown_encounter_is_bad_message(make_registry: RegistryMaker) -> None:
    with pytest.raises(GameError) as error:
        make_registry().create("nope")
    assert error.value.code == "bad_message"


@pytest.mark.asyncio
async def test_join_after_crash_reports_crash(make_registry: RegistryMaker) -> None:
    game = make_registry(_factory(lambda actor_id, hooks: CrashingController())).create(seed=SEED)
    await game.settled()
    assert game.status == "crashed"
    connection = FakeConnection()
    await game.attach(connection)
    await game.settled()
    assert [message.type for message in connection.messages] == ["joined", "log", "snapshot", "chat_status", "error"]
    last = connection.messages[-1]
    assert isinstance(last, Error)
    assert last.code == "game_crashed"


@pytest.mark.asyncio
async def test_get_unknown_game(make_registry: RegistryMaker) -> None:
    registry = make_registry()
    game = registry.create()
    assert registry.get(game.id) is game
    with pytest.raises(GameError) as error:
        registry.get("missing")
    assert error.value.code == "no_game"


@pytest.mark.asyncio
async def test_set_view_on_needs_permission(make_registry: RegistryMaker) -> None:
    game = make_registry(allow_dm_view=False).create(seed=SEED)
    connection = FakeConnection()
    await game.attach(connection)
    await game.settled()
    sent = len(connection.messages)
    with pytest.raises(GameError) as error:
        game.set_view(debug=True)
    assert error.value.code == "dm_view_disabled"
    assert game.debug_view is False
    assert len(connection.messages) == sent


@pytest.mark.asyncio
async def test_set_view_off_needs_no_permission(make_registry: RegistryMaker) -> None:
    game = make_registry(debug_view=True, allow_dm_view=False).create(seed=SEED)
    connection = FakeConnection()
    await game.attach(connection)
    await game.settled()
    game.set_view(debug=False)
    await game.settled()
    snapshot = connection.messages[-1]
    assert isinstance(snapshot, Snapshot)
    assert snapshot.view.debug is False


@pytest.mark.asyncio
async def test_set_view_on_sends_dm_log_and_snapshot(
    make_registry: RegistryMaker, arena_content: Callable[..., ContentDB]
) -> None:
    connection = FakeConnection()
    game = await _fog_game(make_registry, arena_content(FOG_ROWS, FOG_MEMBERS), connection)
    game.set_view(debug=True)
    await game.settled()
    log, snapshot = connection.messages[-2:]
    assert isinstance(log, Log)
    assert NarrationEntry(actor="lurker", text="lurker growls") in log.entries
    assert log.entries == _dm_log(game)
    assert isinstance(snapshot, Snapshot)
    assert snapshot.view.debug is True
    assert game.debug_view is True


@pytest.mark.asyncio
async def test_set_view_off_returns_party_log(
    make_registry: RegistryMaker, arena_content: Callable[..., ContentDB]
) -> None:
    fog_content = arena_content(FOG_ROWS, FOG_MEMBERS)
    connection = FakeConnection()
    game = await _fog_game(make_registry, fog_content, connection)
    game.set_view(debug=True)
    await game.settled()
    _choose(game)
    await game.settled()
    game.set_view(debug=False)
    await game.settled()
    switched = len(connection.messages) - 2
    party_log = _party_log(game)
    for _ in range(2):
        _choose(game)
        await game.settled()
    log, snapshot = connection.messages[switched : switched + 2]
    assert isinstance(log, Log)
    assert log.entries == party_log
    assert "lurker" not in log.model_dump_json()
    assert isinstance(snapshot, Snapshot)
    assert snapshot.view.debug is False
    after = connection.messages[switched:]
    assert not any("lurker" in message.model_dump_json() for message in after)
    sent = [message.events for message in after if isinstance(message, Events)]
    assert sent
    assert sent == _hero_steps(game, fog_content)[-len(sent) :]


@pytest.mark.asyncio
async def test_events_follow_the_view(make_registry: RegistryMaker, arena_content: Callable[..., ContentDB]) -> None:
    fog_content = arena_content(FOG_ROWS, FOG_MEMBERS)
    connection = FakeConnection()
    game = await _fog_game(make_registry, fog_content, connection)
    game.set_view(debug=True)
    await game.settled()
    switched = len(connection.messages)
    _choose(game)
    await game.settled()
    sent = [message.events for message in connection.messages[switched:] if isinstance(message, Events)]
    assert any("lurker" in event.model_dump_json() for events in sent for event in events)
    assert sent == _raw_steps(game, fog_content)[-len(sent) :]


@pytest.mark.asyncio
async def test_load_then_set_view_shows_hidden_events(
    make_registry: RegistryMaker, arena_content: Callable[..., ContentDB]
) -> None:
    fog_content = arena_content(FOG_ROWS, FOG_MEMBERS)
    game = await _fog_game(make_registry, fog_content, FakeConnection())
    loaded = make_registry(_fog_npcs, fog_content).load(game.save())
    connection = FakeConnection()
    await loaded.attach(connection)
    await loaded.settled()
    party_log = _last(connection, Log)
    assert "lurker" not in party_log.model_dump_json()
    loaded.set_view(debug=True)
    await loaded.settled()
    log = _last(connection, Log)
    logged = [entry.events for entry in log.entries if isinstance(entry, EventsEntry)]
    assert logged == _raw_steps(game, fog_content)
    assert any("lurker" in event.model_dump_json() for events in logged for event in events)


@pytest.mark.asyncio
@pytest.mark.parametrize("debug_view", [False, True])
async def test_debug_view_flag_is_the_start_value(make_registry: RegistryMaker, debug_view: bool) -> None:
    game = make_registry(debug_view=debug_view).create(seed=SEED)
    assert game.debug_view is debug_view


def test_llm_npcs_control_every_non_hero(content: ContentDB) -> None:
    state, _ = new_game(content, "wolf_ambush", SEED)
    controllers = llm_npcs(FakePlanner())(
        state, content, NpcHooks(on_narration=lambda actor_id, text: None, on_plan=lambda actor_id, report: None)
    )
    assert set(controllers) == set(_npc_ids(state))
    assert all(isinstance(controller, NpcController) for controller in controllers.values())


@pytest.mark.asyncio
async def test_llm_npcs_forward_on_plan(content: ContentDB) -> None:
    state, _ = new_game(content, "wolf_ambush", SEED)
    while state.pending is not None and state.pending.actor not in _npc_ids(state):
        state, _ = apply(state, END_TURN)
    assert state.pending is not None
    actor_id = state.pending.actor
    plan = TurnPlan(steps=[EndTurnStep()], narration="It lunges.")
    reports: list[tuple[str, PlanReport]] = []
    controllers = llm_npcs(ConstantPlanner(plan))(
        state,
        content,
        NpcHooks(on_narration=lambda actor, text: None, on_plan=lambda actor, report: reports.append((actor, report))),
    )
    await controllers[actor_id].choose(party_view(state, state.creatures[actor_id].party), state.pending)
    assert [(actor, report.plan) for actor, report in reports] == [(actor_id, plan)]


@pytest.mark.asyncio
async def test_npc_plan_only_in_dm_view(make_registry: RegistryMaker, arena_content: Callable[..., ContentDB]) -> None:
    npcs, planners = _planning_fog_npcs()
    connection = FakeConnection()
    game = await _fog_game(make_registry, arena_content(FOG_ROWS, FOG_MEMBERS), connection, npcs)
    assert all(planner.reports for planner in planners.values())
    assert _sent_plans(connection.messages) == []
    switched = len(connection.messages)
    game.set_view(debug=True)
    await game.settled()
    after_switch = connection.messages[switched:]
    assert [message.type for message in after_switch] == ["log", "snapshot", "npc_plan", "npc_plan"]
    assert {plan.actor: plan.plan for plan in _sent_plans(after_switch)} == _last_plans(planners)
    assert all(plan.latency_s == 0.5 for plan in _sent_plans(after_switch))
    planned = {actor_id: len(planner.reports) for actor_id, planner in planners.items()}
    _choose(game)
    await game.settled()
    new_plans = _sent_plans(connection.messages[switched + len(after_switch) :])
    expected = [
        (actor_id, report.plan)
        for actor_id, planner in planners.items()
        for report in planner.reports[planned[actor_id] :]
    ]
    assert new_plans
    assert sorted((plan.actor, plan.plan.narration) for plan in new_plans) == sorted(
        (actor_id, plan.narration) for actor_id, plan in expected
    )


@pytest.mark.asyncio
async def test_attach_in_dm_view_sends_dm_log_and_plans(
    make_registry: RegistryMaker, arena_content: Callable[..., ContentDB]
) -> None:
    npcs, planners = _planning_fog_npcs()
    game = await _fog_game(make_registry, arena_content(FOG_ROWS, FOG_MEMBERS), FakeConnection(), npcs)
    game.set_view(debug=True)
    await game.settled()
    connection = FakeConnection()
    await game.attach(connection)
    await game.settled()
    assert [message.type for message in connection.messages] == [
        "joined",
        "log",
        "snapshot",
        "chat_status",
        "npc_plan",
        "npc_plan",
        "prompt",
    ]
    _, log, snapshot, _, *plans, prompt = connection.messages
    assert isinstance(log, Log)
    assert log.entries == _dm_log(game)
    assert isinstance(snapshot, Snapshot)
    assert snapshot.view.debug is True
    assert {plan.actor: plan.plan for plan in _sent_plans(plans)} == _last_plans(planners)
    assert prompt == game._open_prompt


QUESTION = Question(text="Which?", answers=[Answer(label="End turn", choice=END_TURN)])


async def _say_game(make_registry: RegistryMaker, resolver: FakeResolver) -> tuple[Game, FakeConnection]:
    """A game attached to a connection, at the first hero prompt, whose text resolver is `resolver`."""
    game = make_registry(resolver=resolver).create(seed=SEED)
    connection = FakeConnection()
    await game.attach(connection)
    await game.settled()
    return game, connection


async def _finish_chat(game: Game) -> None:
    assert game._chat_task is not None
    await game._chat_task
    await game.settled()


def _statuses(connection: FakeConnection) -> list[bool]:
    return [message.busy for message in connection.messages if isinstance(message, ChatStatus)]


@pytest.mark.asyncio
async def test_say_without_prompt_only_logs(make_registry: RegistryMaker) -> None:
    resolver = FakeResolver(Matched(choice=END_TURN))
    game = make_registry(resolver=resolver).create(seed=SEED)
    connection = FakeConnection()
    await game.attach(connection)
    game.say("hello")  # the game task has not run yet: no prompt is open
    await game.settled()
    assert _party_log(game)[0] == SayEntry(text="hello", ignored=True)
    assert not resolver.reached.is_set()
    assert _statuses(connection) == [False]
    assert EntryMessage(entry=SayEntry(text="hello", ignored=True)) in connection.messages


@pytest.mark.asyncio
async def test_say_matched_submits_choice(make_registry: RegistryMaker) -> None:
    game, connection = await _say_game(make_registry, FakeResolver(Matched(choice=END_TURN)))
    first = game._open_prompt
    history = len(game.state.history)
    game.say("end my turn")
    assert game._chat_busy
    await _finish_chat(game)
    assert game._open_prompt is not first
    assert _statuses(connection) == [False, True, False]
    assert SayEntry(text="end my turn") in _party_log(game)
    assert len(game.state.history) > history


@pytest.mark.asyncio
async def test_say_ask_logs_question_with_prompt_id(make_registry: RegistryMaker) -> None:
    game, connection = await _say_game(make_registry, FakeResolver(Ask(question=QUESTION)))
    prompt = game._open_prompt
    assert prompt is not None
    game.say("hmm")
    await game._chat_task  # type: ignore[misc]
    entry = QuestionEntry(question=QUESTION, prompt_id=prompt.prompt_id)
    assert _party_log(game)[-1] == entry
    assert _dm_log(game)[-1] == entry
    assert EntryMessage(entry=entry) in connection.messages
    assert game._open_prompt is prompt
    assert _statuses(connection) == [False, True, False]


@pytest.mark.asyncio
async def test_stale_result_dropped_when_prompt_changes(make_registry: RegistryMaker) -> None:
    resolver = FakeResolver(Matched(choice=END_TURN), gated=True)
    game, connection = await _say_game(make_registry, resolver)
    game.say("end my turn")
    await resolver.reached.wait()
    _choose(game)  # a `Choose` arrives while the resolver waits
    await game.settled()
    second = game._open_prompt
    assert second is not None
    resolver.gate.set()
    await game._chat_task  # type: ignore[misc]
    assert game._open_prompt is second
    assert not any(isinstance(message, Error) for message in connection.messages)
    assert _statuses(connection) == [False, True, False]


@pytest.mark.asyncio
async def test_second_say_while_busy_raises_chat_busy(make_registry: RegistryMaker) -> None:
    resolver = FakeResolver(Ask(question=QUESTION), gated=True)
    game, _ = await _say_game(make_registry, resolver)
    game.say("one")
    with pytest.raises(GameError) as refused:
        game.say("two")
    assert refused.value.code == "chat_busy"
    assert [entry for entry in _party_log(game) if isinstance(entry, SayEntry)] == [SayEntry(text="one")]
    resolver.gate.set()
    await game._chat_task  # type: ignore[misc]
    game.say("three")  # idle again


@pytest.mark.asyncio
async def test_resolver_exception_becomes_question(
    make_registry: RegistryMaker, caplog: pytest.LogCaptureFixture
) -> None:
    game, connection = await _say_game(make_registry, FakeResolver(RuntimeError("boom")))
    game.say("do something")
    await game._chat_task  # type: ignore[misc]
    assert "the text resolver failed" in caplog.text
    assert isinstance(_party_log(game)[-1], QuestionEntry)
    assert _statuses(connection) == [False, True, False]


@pytest.mark.asyncio
@pytest.mark.parametrize("raised_by_resolver", [True, False])
async def test_no_option_to_offer_sends_error_without_retry(
    make_registry: RegistryMaker, mocker: MockerFixture, *, raised_by_resolver: bool
) -> None:
    failure: Exception = RuntimeError("boom")
    if raised_by_resolver:
        failure = NoOptionsError("no option")
    game, connection = await _say_game(make_registry, FakeResolver(failure))
    fallback = mocker.patch("dnd.server.games.fallback_question", side_effect=NoOptionsError("no option"))
    game.say("do something")
    await game._chat_task  # type: ignore[misc]
    assert fallback.call_count == (0 if raised_by_resolver else 1)
    errors = [message for message in connection.messages if isinstance(message, Error)]
    assert len(errors) == 1
    assert not any(isinstance(entry, QuestionEntry) for entry in _party_log(game))
    assert _statuses(connection) == [False, True, False]


@pytest.mark.asyncio
async def test_resolver_value_error_is_logged_and_becomes_question(
    make_registry: RegistryMaker, caplog: pytest.LogCaptureFixture
) -> None:
    game, connection = await _say_game(make_registry, FakeResolver(ValueError("validation bug")))
    game.say("do something")
    await game._chat_task  # type: ignore[misc]
    assert "the text resolver failed" in caplog.text
    assert isinstance(_party_log(game)[-1], QuestionEntry)
    assert not any(isinstance(message, Error) for message in connection.messages)


@pytest.mark.asyncio
async def test_choose_refused_while_resolving_is_swallowed(make_registry: RegistryMaker, mocker: MockerFixture) -> None:
    game, connection = await _say_game(make_registry, FakeResolver(Matched(choice=END_TURN)))
    mocker.patch.object(game, "choose", side_effect=GameError("game_over", "the encounter is over"))
    game.say("end my turn")
    await game._chat_task  # type: ignore[misc]
    assert not any(isinstance(message, Error) for message in connection.messages)
    assert _statuses(connection) == [False, True, False]


@pytest.mark.asyncio
async def test_close_cancels_resolution(make_registry: RegistryMaker) -> None:
    resolver = FakeResolver(Ask(question=QUESTION), gated=True)
    game, _connection = await _say_game(make_registry, resolver)
    game.say("one")
    await resolver.reached.wait()
    await game.close()
    assert game._chat_task is not None
    assert game._chat_task.cancelled()


@pytest.mark.asyncio
async def test_attach_sends_busy_status(make_registry: RegistryMaker) -> None:
    resolver = FakeResolver(Ask(question=QUESTION), gated=True)
    game, _ = await _say_game(make_registry, resolver)
    game.say("one")
    rejoined = FakeConnection()
    await game.attach(rejoined)
    await game.settled()
    assert _statuses(rejoined) == [True]
    resolver.gate.set()
    await game._chat_task  # type: ignore[misc]
    await game.settled()
    assert _statuses(rejoined) == [True, False]


@pytest.mark.asyncio
async def test_resolver_and_fallback_get_the_party_view_in_the_dm_view(
    make_registry: RegistryMaker, mocker: MockerFixture
) -> None:
    resolver = FakeResolver(Ask(question=QUESTION))
    game = make_registry(resolver=resolver, debug_view=True).create(seed=SEED)
    await game.attach(FakeConnection())
    await game.settled()
    game.say("one")
    await game._chat_task  # type: ignore[misc]
    assert [view.debug for view in resolver.views] == [False]
    resolver.result = RuntimeError("boom")
    fallback = mocker.patch("dnd.server.games.fallback_question", return_value=Ask(question=QUESTION))
    game.say("two")
    await game._chat_task  # type: ignore[misc]
    assert fallback.call_args.args[0].debug is False


@pytest.mark.asyncio
async def test_stale_ask_is_dropped_without_logging(make_registry: RegistryMaker) -> None:
    resolver = FakeResolver(Ask(question=QUESTION), gated=True)
    game, connection = await _say_game(make_registry, resolver)
    game.say("hmm")
    await resolver.reached.wait()
    _choose(game)
    await game.settled()
    resolver.gate.set()
    await game._chat_task  # type: ignore[misc]
    assert not any(isinstance(entry, QuestionEntry) for entry in _dm_log(game))
    assert not any(
        isinstance(message, EntryMessage) and message.entry.type == "question" for message in connection.messages
    )


@pytest.mark.asyncio
async def test_unexpected_error_after_resolution_is_logged_and_goes_idle(
    make_registry: RegistryMaker, mocker: MockerFixture, caplog: pytest.LogCaptureFixture
) -> None:
    game, connection = await _say_game(make_registry, FakeResolver(RuntimeError("boom")))
    mocker.patch("dnd.server.games.fallback_question", side_effect=KeyError("boom"))
    game.say("hmm")
    await game._chat_task  # type: ignore[misc]
    assert "chat resolution failed" in caplog.text
    assert _statuses(connection) == [False, True, False]
    assert not game._chat_busy


ILLEGAL_CHOICE = AttackChoice(attack="no_such_attack", target="nobody")


@pytest.mark.asyncio
async def test_matched_choice_outside_options_becomes_question(make_registry: RegistryMaker) -> None:
    game, connection = await _say_game(make_registry, FakeResolver(Matched(choice=ILLEGAL_CHOICE)))
    prompt = game._open_prompt
    game.say("do the impossible")
    await _finish_chat(game)
    assert game._open_prompt is prompt
    assert isinstance(_party_log(game)[-1], QuestionEntry)
    assert not any(isinstance(message, Error) for message in connection.messages)


@pytest.mark.asyncio
async def test_registry_rebuilds_npc_ids_for_summons(
    summoner: Summoner, content: ContentDB, keyword_resolver: TextResolver
) -> None:
    state, _, _, _ = summoner(control="own_turn")
    state, _ = apply(state, CastChoice(spell=SPELL_ID, slot=1))
    summon = state.creatures[f"wren.{SPELL_ID}.1"]
    assert summon.id not in basic_npcs(state, content, _NO_HOOKS)  # a hero-party summon is not an NPC
    game = Game(state, content, basic_npcs, resolver=keyword_resolver)
    assert game._controller_for(state, summon) is game._human
    foe_summon = summon.model_copy(update={"party": "foes"})
    state.creatures[foe_summon.id] = foe_summon
    assert isinstance(basic_npcs(state, content, _NO_HOOKS)[foe_summon.id], BasicPolicy)
    assert isinstance(game._controller_for(state, foe_summon), BasicPolicy)


def _hero_save(content: ContentDB, **hero_changes: object) -> SaveFile:
    hero = Hero.fresh(content.characters["aria"]).model_copy(update=hero_changes)
    return SaveFile(
        engine_version=ENGINE_VERSION,
        content_version=content.version,
        encounter="wolf_ambush",
        seed=SEED,
        choices=[],
        heroes=[hero],
        hero_party=HERO_PARTY,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("hero_changes", [{"damage_taken": 999}, {"items": {"no_such_item": 1}}])
async def test_load_save_with_unfit_hero_is_incompatible(
    make_registry: RegistryMaker, content: ContentDB, hero_changes: dict[str, object]
) -> None:
    with pytest.raises(GameError) as error:
        make_registry().load(_hero_save(content, **hero_changes))
    assert error.value.code == "incompatible_save"


@pytest.mark.asyncio
async def test_load_does_not_map_a_value_error_from_replay(
    make_registry: RegistryMaker, content: ContentDB, mocker: MockerFixture
) -> None:
    mocker.patch("dnd.server.games.replay", side_effect=ValueError("boom"))
    with pytest.raises(ValueError, match="boom"):
        make_registry().load(_hero_save(content))
