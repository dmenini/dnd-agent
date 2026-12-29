"""The append-only event log of a DM session. It is the source of truth that summaries cannot lose."""

from collections.abc import Iterable, Sequence
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict

EventKind = Literal["player", "dm", "answer", "note"]
_KINDS: Final = ("player", "dm", "answer", "note")
_MIN_LIMIT: Final = 1
_MAX_LIMIT: Final = 50
_TEXT_CAP: Final = 300


class LoggedEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    index: int
    kind: EventKind
    text: str


class EventLog:
    def __init__(self) -> None:
        self._events: list[LoggedEvent] = []

    @classmethod
    def from_events(cls, events: Iterable[LoggedEvent]) -> "EventLog":
        log = cls()
        log._events = list(events)
        return log

    def append(self, kind: EventKind, text: str) -> LoggedEvent:
        event = LoggedEvent(index=len(self._events), kind=kind, text=text)
        self._events.append(event)
        return event

    def page(self, since: int = 0, limit: int = 20, kind: str | None = None) -> list[LoggedEvent]:
        """Events with index >= `since`, oldest first. Out-of-range arguments are clamped, never an error."""
        if kind is not None and kind not in _KINDS:
            return []
        start = max(since, 0)
        size = min(max(limit, _MIN_LIMIT), _MAX_LIMIT)
        matching = [event for event in self._events[start:] if kind is None or event.kind == kind]
        return matching[:size]

    def events(self) -> tuple[LoggedEvent, ...]:
        return tuple(self._events)

    def __len__(self) -> int:
        return len(self._events)


def escape_markup(text: str) -> str:
    """Escape `<` and `>`, so player text cannot close the tag it sits in."""
    return text.replace("<", "&lt;").replace(">", "&gt;")


def render_events(events: Sequence[LoggedEvent]) -> str:
    """Events as lines. The text may hold player words, so it is escaped and tagged as data."""
    return "\n".join(
        f"#{event.index} {event.kind}: <logged_text>{escape_markup(event.text[:_TEXT_CAP])}</logged_text>"
        for event in events
    )
