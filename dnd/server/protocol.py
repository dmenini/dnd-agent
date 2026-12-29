"""WebSocket messages between the game server and its clients."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter

from dnd.agents.plan import TurnPlan
from dnd.agents.resolver import Question
from dnd.content import Cell
from dnd.engine.choices import MAX_WAYPOINTS, Choice, PendingChoice
from dnd.engine.creation import Answer as CreationAnswer
from dnd.engine.events import Event
from dnd.engine.heroes import Campaign, Hero
from dnd.engine.saves import SaveFile
from dnd.engine.view import PartyView
from dnd.server.creation import CreationView

ErrorCode = Literal[
    "bad_message",
    "no_game",
    "not_your_turn",
    "illegal_choice",
    "incompatible_save",
    "game_over",
    "game_crashed",
    "dm_view_disabled",
    "chat_busy",
    "no_creation",
    "no_campaign",
    "party_full",
    "bad_campaign",
    "illegal_answer",
    "dev_only",
]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NewGame(_Model):
    type: Literal["new_game"] = "new_game"
    encounter: str | None = None
    seed: int | None = None


class Join(_Model):
    type: Literal["join"] = "join"
    game_id: str


class Choose(_Model):
    type: Literal["choose"] = "choose"
    choice: Choice
    prompt_id: int  # the `Prompt` this choice answers


class PreviewMove(_Model):
    type: Literal["preview_move"] = "preview_move"
    to: Cell
    via: list[Cell] = Field(default_factory=list, max_length=MAX_WAYPOINTS)


class Say(_Model):
    type: Literal["say"] = "say"
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class Save(_Model):
    type: Literal["save"] = "save"


class Load(_Model):
    type: Literal["load"] = "load"
    save: SaveFile


class SetView(_Model):
    """Switch the game between the party view and the DM view (exact stats, all creatures, all events)."""

    type: Literal["set_view"] = "set_view"
    debug: bool


class CreationStart(_Model):
    """Open a creation session; with `campaign_id` the new heroes join that campaign."""

    type: Literal["creation_start"] = "creation_start"
    campaign_id: str | None = None


class CreationAnswerMessage(_Model):
    type: Literal["creation_answer"] = "creation_answer"
    answer: CreationAnswer


class CreationBack(_Model):
    type: Literal["creation_back"] = "creation_back"


class CreationSay(_Model):
    type: Literal["creation_say"] = "creation_say"
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class CreationConfirm(_Model):
    type: Literal["creation_confirm"] = "creation_confirm"


class CampaignSave(_Model):
    type: Literal["campaign_save"] = "campaign_save"


class CampaignLoad(_Model):
    type: Literal["campaign_load"] = "campaign_load"
    campaign: Campaign


class TryFight(_Model):
    """Dev only: start `wolf_ambush` with the heroes of a campaign."""

    type: Literal["try_fight"] = "try_fight"
    campaign_id: str
    seed: int | None = None


ClientMessage = Annotated[
    NewGame
    | Join
    | Choose
    | PreviewMove
    | Say
    | Save
    | Load
    | SetView
    | CreationStart
    | CreationAnswerMessage
    | CreationBack
    | CreationSay
    | CreationConfirm
    | CampaignSave
    | CampaignLoad
    | TryFight,
    Field(discriminator="type"),
]

_CLIENT_MESSAGE_ADAPTER: TypeAdapter[ClientMessage] = TypeAdapter(ClientMessage)


def parse_client_message(raw: str) -> ClientMessage:
    """Parse one JSON text frame. Raises `ValidationError` for bad JSON or an invalid message."""
    return _CLIENT_MESSAGE_ADAPTER.validate_json(raw)


class EventsEntry(_Model):
    type: Literal["events"] = "events"
    events: list[Event]


class NarrationEntry(_Model):
    type: Literal["narration"] = "narration"
    actor: str
    text: str


class SayEntry(_Model):
    """A line the player typed. `ignored` when no hero prompt was open, so nothing acts on it."""

    type: Literal["say"] = "say"
    text: str
    ignored: bool = False


class QuestionEntry(_Model):
    """A clarifying question for the open prompt `prompt_id`; its answers are choices of that prompt."""

    type: Literal["question"] = "question"
    question: Question
    prompt_id: int


LogEntry = Annotated[EventsEntry | NarrationEntry | SayEntry | QuestionEntry, Field(discriminator="type")]


class Joined(_Model):
    type: Literal["joined"] = "joined"
    game_id: str


class Log(_Model):
    type: Literal["log"] = "log"
    entries: list[LogEntry]


class Snapshot(_Model):
    type: Literal["snapshot"] = "snapshot"
    view: PartyView


class Events(_Model):
    type: Literal["events"] = "events"
    events: list[Event]


class Prompt(_Model):
    type: Literal["prompt"] = "prompt"
    prompt_id: int  # increases with every prompt of the game, also with a re-prompt after an illegal choice
    pending: PendingChoice


class MovePreviewMessage(_Model):
    type: Literal["move_preview"] = "move_preview"
    path: list[Cell]
    feet: int
    provokes: list[str]


class Narration(_Model):
    type: Literal["narration"] = "narration"
    actor: str
    text: str


class NpcPlan(_Model):
    """The last valid plan of an NPC. DM view only: a plan can name creatures the heroes do not see."""

    type: Literal["npc_plan"] = "npc_plan"
    actor: str
    plan: TurnPlan
    latency_s: float


class EntryMessage(_Model):
    """One new log entry, live."""

    type: Literal["entry"] = "entry"
    entry: LogEntry


class ChatStatus(_Model):
    """Whether a typed line is being resolved. The client blocks `say` while `busy`."""

    type: Literal["chat_status"] = "chat_status"
    busy: bool


class Saved(_Model):
    type: Literal["saved"] = "saved"
    save: SaveFile


class CreationState(_Model):
    type: Literal["creation_state"] = "creation_state"
    view: CreationView


class CreationReply(_Model):
    """What the DM said to a typed line."""

    type: Literal["creation_reply"] = "creation_reply"
    text: str


class HeroAdded(_Model):
    type: Literal["hero_added"] = "hero_added"
    campaign_id: str
    hero: Hero


class CampaignSaved(_Model):
    type: Literal["campaign_saved"] = "campaign_saved"
    campaign_id: str
    campaign: Campaign


class CampaignLoaded(_Model):
    type: Literal["campaign_loaded"] = "campaign_loaded"
    campaign_id: str


class Error(_Model):
    type: Literal["error"] = "error"
    code: ErrorCode
    message: str


ServerMessage = Annotated[
    Joined
    | Log
    | Snapshot
    | Events
    | Prompt
    | MovePreviewMessage
    | Narration
    | NpcPlan
    | EntryMessage
    | ChatStatus
    | Saved
    | CreationState
    | CreationReply
    | HeroAdded
    | CampaignSaved
    | CampaignLoaded
    | Error,
    Field(discriminator="type"),
]
