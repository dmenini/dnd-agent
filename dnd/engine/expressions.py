"""Safe evaluation of content expressions such as `1d8 + str_mod`."""

import ast
import re
from collections.abc import Mapping

from pydantic import BaseModel

from dnd.content.expressions import (
    DICE_TERM,
    VARIABLE_NAMES,
    ExpressionError,
    check_dice_term,
    check_length,
    parse_expression,
    validate_expression,
)
from dnd.engine.dice import Dice

__all__ = ["VARIABLE_NAMES", "Evaluated", "ExpressionError", "evaluate", "validate_expression"]


class Evaluated(BaseModel):
    total: int
    dice: list[int]


def evaluate(
    expression: int | str,
    variables: Mapping[str, int],
    dice: Dice | None = None,
    *,
    crit: bool = False,
) -> Evaluated:
    if isinstance(expression, int):
        return Evaluated(total=expression, dice=[])
    check_length(expression)
    rolled: list[int] = []

    def roll_term(match: re.Match[str]) -> str:
        if dice is None:
            msg = f"expression {expression!r} has dice but no Dice was given"
            raise ExpressionError(msg)
        count = int(match[1]) * (2 if crit else 1)
        sides = int(match[2])
        check_dice_term(int(match[1]), sides, expression)
        values = [dice.die(sides) for _ in range(count)]
        rolled.extend(values)
        return str(sum(values))

    tree = parse_expression(DICE_TERM.sub(roll_term, expression))
    return Evaluated(total=_evaluate_node(tree.body, variables), dice=rolled)


def _evaluate_node(node: ast.expr, variables: Mapping[str, int]) -> int:
    match node:
        case ast.Constant(value=int() as value):
            return value
        case ast.Name(id=name):
            if name not in variables:
                msg = f"missing value for variable {name!r}"
                raise ExpressionError(msg)
            return variables[name]
        case ast.BinOp(left=left, op=operator, right=right):
            return _apply_operator(operator, _evaluate_node(left, variables), _evaluate_node(right, variables))
        case ast.UnaryOp(operand=operand):
            return -_evaluate_node(operand, variables)
        case ast.Call(func=ast.Name(id=name), args=arguments):
            values = [_evaluate_node(argument, variables) for argument in arguments]
            return min(values) if name == "min" else max(values)
        case _:
            msg = "unsupported syntax in expression"
            raise ExpressionError(msg)


def _apply_operator(operator: ast.operator, left: int, right: int) -> int:
    match operator:
        case ast.Add():
            return left + right
        case ast.Sub():
            return left - right
        case ast.Mult():
            return left * right
        case _:
            if right == 0:
                msg = "division by zero in expression"
                raise ExpressionError(msg)
            return left // right
