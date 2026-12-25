"""A controller that replays a fixed list of choices."""

from collections.abc import Sequence

from dnd.engine.choices import Choice, PendingChoice
from dnd.engine.view import PartyView


class ScriptExhausted(RuntimeError):  # noqa: N818
    """Raised when a scripted controller is asked for more choices than it holds."""


class ScriptedController:
    def __init__(self, choices: Sequence[Choice]) -> None:
        self._choices = list(choices)
        self._next = 0

    async def choose(self, view: PartyView, pending: PendingChoice) -> Choice:  # noqa: ARG002
        if self._next >= len(self._choices):
            msg = "scripted controller has no choices left"
            raise ScriptExhausted(msg)
        choice = self._choices[self._next]
        self._next += 1
        return choice
