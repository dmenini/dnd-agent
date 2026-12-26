"""The controller protocol: anything that can answer a pending choice."""

from typing import Protocol, runtime_checkable

from dnd.engine.choices import Choice, PendingChoice
from dnd.engine.events import Event
from dnd.engine.view import PartyView


class Controller(Protocol):
    async def choose(self, view: PartyView, pending: PendingChoice) -> Choice: ...


@runtime_checkable
class Observer(Protocol):
    """A controller that also remembers what its party saw."""

    def observe(self, view: PartyView, events: list[Event]) -> None: ...
