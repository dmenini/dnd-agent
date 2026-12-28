import pytest

from dnd.content import RollMode
from dnd.engine.dice import Dice


def test_same_seed_same_sequence() -> None:
    first, second = Dice(seed=7), Dice(seed=7)
    assert [first.die(20) for _ in range(50)] == [second.die(20) for _ in range(50)]


def test_counter_advances_per_die() -> None:
    dice = Dice(seed=1)
    for _ in range(3):
        dice.die(6)
    assert dice.counter == 3


def test_forced_values_are_used_first() -> None:
    dice = Dice(seed=1, forced=[20, 1])
    assert [dice.die(20), dice.die(20)] == [20, 1]
    assert dice.forced == []


@pytest.mark.parametrize("forced", [[7], [0]])
def test_forced_value_out_of_range_raises(forced: list[int]) -> None:
    with pytest.raises(ValueError, match="forced"):
        Dice(seed=1, forced=forced).die(6)


@pytest.mark.parametrize(
    ("mode", "forced", "kept"), [("normal", [9], 9), ("advantage", [4, 15], 15), ("disadvantage", [4, 15], 4)]
)
def test_d20_modes(mode: RollMode, forced: list[int], kept: int) -> None:
    assert Dice(seed=0, forced=forced).d20(mode).kept == kept
