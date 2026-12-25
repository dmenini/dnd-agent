"""Deterministic, seedable dice."""

import random
import re
from typing import Literal

from pydantic import BaseModel, Field

RollMode = Literal["normal", "advantage", "disadvantage"]

_EXPRESSION_PATTERN = re.compile(r"^(?:(?P<count>\d+)d(?P<sides>\d+)(?P<bonus>[+-]\d+)?|(?P<flat>-?\d+))$")


class RollResult(BaseModel):
    expression: str
    dice: list[int]
    bonus: int
    total: int


class D20Result(BaseModel):
    mode: RollMode
    rolls: list[int]
    kept: int


class Dice(BaseModel):
    """Seeded dice. Each die derives from `seed` and `counter`, so a state replays exactly."""

    seed: int
    counter: int = 0
    forced: list[int] = Field(default_factory=list)

    def die(self, sides: int) -> int:
        if self.forced:
            value = self.forced.pop(0)
            if not 1 <= value <= sides:
                msg = f"forced value {value} is not valid for a d{sides}"
                raise ValueError(msg)
        else:
            value = random.Random(f"{self.seed}:{self.counter}").randint(1, sides)  # noqa: S311
        self.counter += 1
        return value

    def roll(self, expression: str, *, crit: bool = False) -> RollResult:
        match = _EXPRESSION_PATTERN.match(expression.replace(" ", ""))
        if match is None:
            msg = f"invalid dice expression: {expression!r}"
            raise ValueError(msg)
        if match["flat"] is not None:
            flat = int(match["flat"])
            return RollResult(expression=expression, dice=[], bonus=flat, total=flat)
        count = int(match["count"]) * (2 if crit else 1)
        bonus = int(match["bonus"] or 0)
        dice = [self.die(int(match["sides"])) for _ in range(count)]
        return RollResult(expression=expression, dice=dice, bonus=bonus, total=sum(dice) + bonus)

    def d20(self, mode: RollMode) -> D20Result:
        rolls = [self.die(20) for _ in range(1 if mode == "normal" else 2)]
        kept = min(rolls) if mode == "disadvantage" else max(rolls)
        return D20Result(mode=mode, rolls=rolls, kept=kept)
