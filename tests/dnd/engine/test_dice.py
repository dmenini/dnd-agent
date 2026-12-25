import pytest

from dnd.engine.dice import Dice, RollMode


def test_same_seed_same_sequence() -> None:
    first, second = Dice(seed=7), Dice(seed=7)
    assert [first.die(20) for _ in range(50)] == [second.die(20) for _ in range(50)]


def test_counter_advances_per_die() -> None:
    dice = Dice(seed=1)
    dice.roll("3d6")
    assert dice.counter == 3


def test_forced_values_are_used_first() -> None:
    dice = Dice(seed=1, forced=[20, 1])
    assert [dice.die(20), dice.die(20)] == [20, 1]
    assert dice.forced == []


@pytest.mark.parametrize("forced", [[7], [0]])
def test_forced_value_out_of_range_raises(forced: list[int]) -> None:
    with pytest.raises(ValueError, match="forced"):
        Dice(seed=1, forced=forced).die(6)


@pytest.mark.parametrize(("expression", "forced", "total"), [("2d4+2", [1, 3], 6), ("1d8-1", [5], 4), ("3", [], 3)])
def test_roll_totals(expression: str, forced: list[int], total: int) -> None:
    assert Dice(seed=0, forced=forced).roll(expression).total == total


def test_crit_doubles_dice_not_bonus() -> None:
    result = Dice(seed=0, forced=[1, 2, 3, 4]).roll("2d6+3", crit=True)
    assert result.dice == [1, 2, 3, 4]
    assert result.total == 13


def test_invalid_expression_raises() -> None:
    with pytest.raises(ValueError, match="expression"):
        Dice(seed=0).roll("banana")


@pytest.mark.parametrize(
    ("mode", "forced", "kept"), [("normal", [9], 9), ("advantage", [4, 15], 15), ("disadvantage", [4, 15], 4)]
)
def test_d20_modes(mode: RollMode, forced: list[int], kept: int) -> None:
    assert Dice(seed=0, forced=forced).d20(mode).kept == kept
