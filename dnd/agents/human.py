"""A controller that waits for a person to answer through some transport."""

import asyncio
from collections.abc import Awaitable, Callable

from dnd.engine.choices import Choice, PendingChoice
from dnd.engine.view import PartyView


class NotYourTurn(RuntimeError):  # noqa: N818
    """Raised when a choice arrives while no prompt is open."""


class HumanController:
    """Sends each prompt out with `on_prompt` and waits for `submit`. It never chooses on its own."""

    def __init__(self, on_prompt: Callable[[PendingChoice], Awaitable[None]]) -> None:
        self._on_prompt = on_prompt
        self._prompt: PendingChoice | None = None
        self._answer: asyncio.Future[Choice] | None = None

    @property
    def current_prompt(self) -> PendingChoice | None:
        return self._prompt

    async def choose(self, view: PartyView, pending: PendingChoice) -> Choice:  # noqa: ARG002
        answer: asyncio.Future[Choice] = asyncio.get_running_loop().create_future()
        self._prompt = pending
        self._answer = answer
        try:
            await self._on_prompt(pending)
            return await answer
        finally:
            self._prompt = None
            self._answer = None

    def submit(self, choice: Choice) -> None:
        if self._answer is None or self._answer.done():
            msg = "no prompt is waiting for a choice"
            raise NotYourTurn(msg)
        self._answer.set_result(choice)
        self._prompt = None
