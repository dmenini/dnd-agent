"""The DM brain port. It holds no `strands` import, so sessions can use it without the LLM stack."""

from typing import Protocol

from dnd.agents.dm.creation_tools import CreationPort
from dnd.agents.dm.events import escape_markup


class DmError(RuntimeError):
    """The DM agent call failed or returned nothing."""


class DmBrain(Protocol):
    async def say(self, skill: str, port: CreationPort, text: str) -> str:
        """The DM's reply to what the player typed. Raises `DmError` on any failure."""
        ...

    def forget(self, port: CreationPort) -> None:
        """Drop what the brain keeps for this port. Called when the session closes."""
        ...


def render_player_turn(text: str) -> str:
    """Player text as data: `<` and `>` are escaped, so the text cannot leave the tag."""
    return f"<player_text>{escape_markup(text)}</player_text>"
