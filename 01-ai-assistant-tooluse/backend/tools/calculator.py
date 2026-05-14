"""Safe mathematical expression evaluator.

Algorithm: AST-based evaluation (not eval()) for security.
Supports: +, -, *, /, **, %, //, sin, cos, sqrt, log, etc.
"""

from __future__ import annotations

import ast
import math
import operator
from typing import Any

from loguru import logger

from tools import registry

# Supported operators mapped to their implementations
_OPERATORS: dict[type, Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}

_FUNCTIONS: dict[str, Any] = {
    "abs": abs,
    "round": round,
    "min": min,
    "max": max,
    "sum": sum,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "asin": math.asin,
    "acos": math.acos,
    "atan": math.atan,
    "sqrt": math.sqrt,
    "log": math.log,
    "log10": math.log10,
    "exp": math.exp,
    "ceil": math.ceil,
    "floor": math.floor,
    "pi": math.pi,
    "e": math.e,
    "degrees": math.degrees,
    "radians": math.radians,
}

_CONSTANTS: dict[str, float] = {
    "pi": math.pi,
    "e": math.e,
    "tau": math.tau,
    "inf": math.inf,
}


class _SafeEvaluator(ast.NodeVisitor):
    """AST-based expression evaluator — no eval() used."""

    def visit_Constant(self, node: ast.Constant) -> float:
        if isinstance(node.value, (int, float)):
            return float(node.value)
        raise ValueError(f"Unsupported constant: {node.value}")

    def visit_Num(self, node: ast.Num) -> float:
        return float(node.n)

    def visit_BinOp(self, node: ast.BinOp) -> float:
        op_type = type(node.op)
        if op_type not in _OPERATORS:
            raise ValueError(f"Unsupported operator: {op_type.__name__}")
        left = self.visit(node.left)
        right = self.visit(node.right)
        return _OPERATORS[op_type](left, right)

    def visit_UnaryOp(self, node: ast.UnaryOp) -> float:
        op_type = type(node.op)
        if op_type not in _OPERATORS:
            raise ValueError(f"Unsupported unary operator: {op_type.__name__}")
        operand = self.visit(node.operand)
        return _OPERATORS[op_type](operand)

    def visit_Call(self, node: ast.Call) -> float:
        func_name = node.func.id if isinstance(node.func, ast.Name) else None
        if func_name not in _FUNCTIONS:
            raise ValueError(f"Unsupported function: {func_name}")
        args = [self.visit(arg) for arg in node.args]
        return _FUNCTIONS[func_name](*args)

    def visit_Name(self, node: ast.Name) -> float:
        if node.id in _CONSTANTS:
            return _CONSTANTS[node.id]
        raise ValueError(f"Unknown variable: {node.id}")

    def visit_Expression(self, node: ast.Expression) -> float:
        return self.visit(node.body)

    def evaluate(self, expression: str) -> float:
        tree = ast.parse(expression.strip(), mode="eval")
        if not isinstance(tree, ast.Expression):
            raise ValueError("Invalid expression")
        return self.visit(tree)


@registry.register(
    name="calculate",
    description="Evaluate a mathematical expression. Supports +, -, *, /, **, %, sqrt(), sin(), cos(), log(), pi, e, etc.",
    cache_ttl=float("inf"),  # Pure functions are always cached
    timeout=5.0,
)
def calculate(expression: str) -> str:
    logger.info("Evaluating: {}", expression)
    try:
        evaluator = _SafeEvaluator()
        result = evaluator.evaluate(expression)
        # Format nicely
        if result == int(result) and not isinstance(result, bool):
            result_str = str(int(result))
        else:
            result_str = f"{result:.6f}".rstrip("0").rstrip(".")
        return f"{expression} = {result_str}"
    except Exception as e:
        raise ValueError(f"Failed to evaluate '{expression}': {e}")
