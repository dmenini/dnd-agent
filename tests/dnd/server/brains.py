"""Fake DM brains for the server tests."""

from dnd.agents.dm.brain import DmError
from dnd.agents.dm.creation_tools import CreationPort, answer_step, confirm_hero

BRAIN_REPLY = "The DM speaks."


class AnsweringBrain:
    """A brain that answers the first option of the current step through the tool functions."""

    def __init__(self) -> None:
        self.forgotten: list[CreationPort] = []

    async def say(self, skill: str, port: CreationPort, text: str) -> str:
        answer_step(port, picks=[1])
        return BRAIN_REPLY

    def forget(self, port: CreationPort) -> None:
        self.forgotten.append(port)


class FailingBrain(AnsweringBrain):
    async def say(self, skill: str, port: CreationPort, text: str) -> str:
        raise DmError("down")


class ConfirmingBrain(AnsweringBrain):
    """A brain that confirms the hero, as the model does after the player agrees to the review."""

    async def say(self, skill: str, port: CreationPort, text: str) -> str:
        confirm_hero(port)
        return BRAIN_REPLY
