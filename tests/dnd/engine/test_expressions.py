import pytest

from dnd.content.expressions import validate_expression
from dnd.engine.dice import Dice
from dnd.engine.expressions import ExpressionError, evaluate

VARIABLES = {
    "level": 3,
    "proficiency_bonus": 2,
    "str_mod": 3,
    "dex_mod": 1,
    "con_mod": 2,
    "int_mod": -1,
    "wis_mod": 1,
    "cha_mod": 0,
}


@pytest.mark.parametrize(
    ("expression", "total"),
    [
        (5, 5),
        ("level * 5", 15),
        ("str_mod + proficiency_bonus", 5),
        ("max(1, int_mod)", 1),
        ("min(1, int_mod)", -1),
        ("-int_mod", 1),
        ("(level + 1) // 2", 2),
    ],
)
def test_evaluates_without_dice(expression: int | str, total: int) -> None:
    assert evaluate(expression, VARIABLES).total == total


def test_dice_terms_use_dice() -> None:
    result = evaluate("1d10 + level", VARIABLES, Dice(seed=0, forced=[4]))
    assert result.total == 7
    assert result.dice == [4]


def test_crit_doubles_dice_terms() -> None:
    result = evaluate("1d8 + str_mod", VARIABLES, Dice(seed=0, forced=[2, 5]), crit=True)
    assert result.total == 10
    assert result.dice == [2, 5]


@pytest.mark.parametrize(
    "expression",
    ["__import__('os')", "level.real", "unknown_var + 1", "1d6", "[1]", "level if 1 else 2", "1 +", "level ** 2"],
)
def test_rejects_unsafe_or_invalid(expression: str) -> None:
    with pytest.raises(ExpressionError):
        evaluate(expression, VARIABLES)


def test_unknown_variable_is_named() -> None:
    with pytest.raises(ExpressionError, match="unknown_var"):
        evaluate("unknown_var + 1", VARIABLES)


@pytest.mark.parametrize(
    ("expression", "valid"),
    [("2d4 + 2", True), ("level * 5", True), (7, True), ("foo", False), ("1 +", False), ("level.real", False)],
)
def test_validate_expression(expression: int | str, valid: bool) -> None:
    if valid:
        validate_expression(expression)
    else:
        with pytest.raises(ExpressionError):
            validate_expression(expression)


@pytest.mark.parametrize(
    "expression",
    [
        "101d6",
        "1d1001",
        "1d0",
        "3000000d6",
        "1 + " * 60 + "1",
        "-" * 100000 + "1",
        "1+" * 50000 + "1",
        "-" * 190 + "1 + 1d1001",
        "(" * 150 + "1" + ")" * 150,
    ],
)
def test_rejects_oversized_expressions(expression: str) -> None:
    with pytest.raises(ExpressionError):
        validate_expression(expression)
    with pytest.raises(ExpressionError):
        evaluate(expression, VARIABLES, Dice(seed=0))
