"""Grammar check for content expressions. It never rolls dice."""

import ast
import re

VARIABLE_NAMES = (
    "level",
    "proficiency_bonus",
    "str_mod",
    "dex_mod",
    "con_mod",
    "int_mod",
    "wis_mod",
    "cha_mod",
    "spell_attack",
    "spell_dc",
    "spell_level",
    "damage",
)
DICE_TERM = re.compile(r"\b(\d+)d(\d+)\b")
FUNCTION_NAMES = ("min", "max")
MAX_EXPRESSION_LENGTH = 200
MAX_DICE_COUNT = 100
MAX_DICE_SIDES = 1000

_BINARY_OPERATORS = (ast.Add, ast.Sub, ast.Mult, ast.FloorDiv)


class ExpressionError(ValueError):
    """Raised when an expression is malformed, unsafe or uses an unknown name."""


def parse_expression(source: str) -> ast.Expression:
    """Parse `source` (dice terms already replaced) and reject anything outside the grammar."""
    check_length(source)
    try:
        tree = ast.parse(source.strip(), mode="eval")
        _check_node(tree.body, source)
    except (SyntaxError, RecursionError, MemoryError) as error:
        msg = f"invalid expression {source!r}"
        raise ExpressionError(msg) from error
    return tree


def check_length(source: str) -> None:
    if len(source) > MAX_EXPRESSION_LENGTH:
        msg = f"expression is longer than {MAX_EXPRESSION_LENGTH} characters"
        raise ExpressionError(msg)


def check_dice_term(count: int, sides: int, source: str) -> None:
    if not 1 <= sides <= MAX_DICE_SIDES or count > MAX_DICE_COUNT:
        msg = f"dice term in {source!r} must have at most {MAX_DICE_COUNT} dice and 1 to {MAX_DICE_SIDES} sides"
        raise ExpressionError(msg)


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
    check_length(expression)

    def check_term(match: re.Match[str]) -> str:
        check_dice_term(int(match[1]), int(match[2]), expression)
        return "1"

    parse_expression(DICE_TERM.sub(check_term, expression))
