"""Plain-Python tools the agent can call."""

import ast
import operator
from datetime import datetime
from zoneinfo import ZoneInfo

_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def _eval_node(node: ast.AST) -> float:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        return _BIN_OPS[type(node.op)](_eval_node(node.left), _eval_node(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return _UNARY_OPS[type(node.op)](_eval_node(node.operand))
    raise ValueError(f"Unsupported expression element: {type(node).__name__}")


def calculator(expression: str) -> str:
    """Evaluate a basic arithmetic expression (+, -, *, /, //, %, ** and parentheses).

    Args:
        expression: The arithmetic expression, e.g. "2 * (3 + 4)".
    """
    try:
        tree = ast.parse(expression, mode="eval")
        result = _eval_node(tree.body)
        return str(result)
    except Exception as exc:  # noqa: BLE001 - report the failure back to the model
        return f"Error: {exc}"


def current_time(timezone: str = "UTC") -> str:
    """Return the current date and time in the given IANA timezone.

    Args:
        timezone: IANA timezone name, e.g. "UTC" or "Europe/Berlin".
    """
    try:
        now = datetime.now(ZoneInfo(timezone))
    except Exception as exc:  # noqa: BLE001
        return f"Error: unknown timezone {timezone!r} ({exc})"
    return now.strftime("%Y-%m-%d %H:%M:%S %Z")
