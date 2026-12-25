"""The controller protocol: anything that can answer a pending choice."""

from typing import Protocol

from dnd.engine.choices import Choice, PendingChoice
from dnd.engine.view import PartyView


class Controller(Protocol):
    async def choose(self, view: PartyView, pending: PendingChoice) -> Choice: ...
