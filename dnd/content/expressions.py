"""Grammar check for content expressions. It never rolls dice."""

import ast
import re

VARIABLE_NAMES = ("level", "proficiency_bonus", "str_mod", "dex_mod", "con_mod", "int_mod", "wis_mod", "cha_mod")
DICE_TERM = re.compile(r"\b(\d+)d(\d+)\b")
FUNCTION_NAMES = ("min", "max")

_BINARY_OPERATORS = (ast.Add, ast.Sub, ast.Mult, ast.FloorDiv)


class ExpressionError(ValueError):
    """Raised when an expression is malformed, unsafe or uses an unknown name."""


def parse_expression(source: str) -> ast.Expression:
    """Parse `source` (dice terms already replaced) and reject anything outside the grammar."""
    try:
        tree = ast.parse(source.strip(), mode="eval")
    except SyntaxError as error:
        msg = f"invalid expression {source!r}"
        raise ExpressionError(msg) from error
    _check_node(tree.body, source)
    return tree


def _check_node(node: ast.expr, source: str) -> None:
    match node:
        case ast.Constant(value=value) if type(value) is int:
            return
        case ast.Name(id=name):
            if name not in VARIABLE_NAMES:
                msg = f"unknown variable {name!r} in expression {source!r}"
                raise ExpressionError(msg)
        case ast.BinOp(left=left, op=operator, right=right) if isinstance(operator, _BINARY_OPERATORS):
            _check_node(left, source)
            _check_node(right, source)
        case ast.UnaryOp(op=ast.USub(), operand=operand):
            _check_node(operand, source)
        case ast.Call(func=ast.Name(id=name), args=arguments, keywords=[]) if (
            name in FUNCTION_NAMES and len(arguments) == 2  # noqa: PLR2004
        ):
            for argument in arguments:
                _check_node(argument, source)
        case _:
            msg = f"unsupported syntax in expression {source!r}"
            raise ExpressionError(msg)


def validate_expression(expression: int | str) -> None:
    """Check syntax and names without rolling."""
    if isinstance(expression, int):
        return
    parse_expression(DICE_TERM.sub("1", expression))
