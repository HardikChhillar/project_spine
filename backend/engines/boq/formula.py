"""Safe arithmetic evaluator for formulas stored in the activity book.

We never call eval(). Formulas come from a CSV that humans edit, so we parse them
with `ast` and allow only numbers, + - * / **, parentheses and the variables below.
  N nos | L length | B breadth/thickness | H height/depth | D bar diameter (mm)
"""
from __future__ import annotations

import ast
import operator
from typing import Mapping, Set

VARIABLES = frozenset({"N", "L", "B", "H", "D"})
_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.Pow: operator.pow}
_UN = {ast.USub: operator.neg, ast.UAdd: operator.pos}


class FormulaError(ValueError):
    pass


def _parse(expr: str) -> ast.AST:
    try:
        return ast.parse(expr, mode="eval").body
    except SyntaxError as exc:
        raise FormulaError(f"Bad formula '{expr}': {exc.msg}") from exc


def _check(node: ast.AST) -> None:
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
        _check(node.left)
        _check(node.right)
    elif isinstance(node, ast.UnaryOp) and type(node.op) in _UN:
        _check(node.operand)
    elif isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) \
            and not isinstance(node.value, bool):
        return
    elif isinstance(node, ast.Name) and node.id in VARIABLES:
        return
    else:
        raise FormulaError(f"Disallowed element in formula: {ast.dump(node)[:60]}")


def validate(expr: str) -> Set[str]:
    """Raise FormulaError if unsafe/invalid. Return the variables the formula needs."""
    tree = _parse(expr)
    _check(tree)
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}


def _eval(node: ast.AST, values: Mapping[str, float]) -> float:
    if isinstance(node, ast.BinOp):
        return _BIN[type(node.op)](_eval(node.left, values), _eval(node.right, values))
    if isinstance(node, ast.UnaryOp):
        return _UN[type(node.op)](_eval(node.operand, values))
    if isinstance(node, ast.Constant):
        return node.value
    return values[node.id]  # ast.Name, already validated


def evaluate(expr: str, values: Mapping[str, float]) -> float:
    tree = _parse(expr)
    _check(tree)
    return _eval(tree, values)
