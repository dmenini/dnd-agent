"""Safe evaluation of content expressions such as `1d8 + str_mod`."""

import ast
import re
from collections.abc import Mapping

from pydantic import BaseModel

from dnd.content.expressions import (
    DICE_TERM,
    ExpressionError,
    check_dice_term,
    check_length,
    parse_expression,
)
from dnd.engine.dice import Dice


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


def fill_variables(expression: int | str, variables: Mapping[str, int]) -> int | str:
    """Put the values of `variables` into `expression` and keep its dice, for example `1d8 + wis_mod` -> `1d8 - 1`.

    It rewrites the syntax tree, not the text, so a negative value keeps its meaning next to any operator.
    """
    if isinstance(expression, int):
        return expression
    check_length(expression)
    dice_terms: list[str] = []

    def hold_term(match: re.Match[str]) -> str:
        dice_terms.append(match[0])
        return f"_dice_{len(dice_terms) - 1}"

    tree = ast.parse(DICE_TERM.sub(hold_term, expression).strip(), mode="eval")
    filled = ast.unparse(_Filler(variables).visit(tree))
    return re.sub(r"\b_dice_(\d+)\b", lambda match: dice_terms[int(match[1])], filled)


class _Filler(ast.NodeTransformer):
    """Replaces known names with their values and writes `a + -n` as `a - n` and `a - -n` as `a + n`."""

    def __init__(self, variables: Mapping[str, int]) -> None:
        self._variables = variables

    def visit_Name(self, node: ast.Name) -> ast.expr:
        return ast.Constant(self._variables[node.id]) if node.id in self._variables else node

    def visit_BinOp(self, node: ast.BinOp) -> ast.expr:
        self.generic_visit(node)
        match node.op, node.right:
            case ast.Add() | ast.Sub(), ast.Constant(value=int() as value) if value < 0:
                flipped = ast.Sub() if isinstance(node.op, ast.Add) else ast.Add()
                return ast.BinOp(left=node.left, op=flipped, right=ast.Constant(-value))
        return node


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
