"""The DM brain port. It holds no `strands` import, so sessions can use it without the LLM stack."""

from typing import Protocol

from dnd.agents.dm.creation_tools import CreationPort


class DmError(RuntimeError):
    """The DM agent call failed or returned nothing."""


class DmBrain(Protocol):
    async def say(self, skill: str, port: CreationPort, text: str) -> str:
        """The DM's reply to what the player typed. Raises `DmError` on any failure."""
        ...


def render_player_turn(text: str) -> str:
    """Player text as data: `<` and `>` are escaped, so the text cannot leave the tag."""
    escaped = text.replace("<", "&lt;").replace(">", "&gt;")
    return f"<player_text>{escaped}</player_text>"
