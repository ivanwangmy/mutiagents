from __future__ import annotations

import ast
import math
import operator
import re
from typing import Any

from app.tools.base import ToolDefinition, ToolResult

MAX_EXPRESSION_LENGTH = 300
MAX_POWER = 12

# 把 15% 这类百分比字面量改写为 (15/100)，同时避开 10%3 这种取模表达式
_PERCENT = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)%(?![\d.])")

_BINOPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCS = {
    "sqrt": math.sqrt,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "asin": math.asin,
    "acos": math.acos,
    "atan": math.atan,
    "log": math.log,
    "log2": math.log2,
    "log10": math.log10,
    "exp": math.exp,
    "pow": pow,
    "hypot": math.hypot,
    "degrees": math.degrees,
    "radians": math.radians,
    "abs": abs,
    "round": round,
    "floor": math.floor,
    "ceil": math.ceil,
    "factorial": math.factorial,
}
_CONSTS = {"pi": math.pi, "e": math.e}


def _eval_node(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)):
            return node.value
        raise ValueError("仅支持数字常量")
    if isinstance(node, ast.BinOp) and type(node.op) in _BINOPS:
        left = _eval_node(node.left)
        right = _eval_node(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > MAX_POWER:
            raise ValueError(f"指数绝对值不能超过 {MAX_POWER}")
        return _BINOPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return _UNARY[type(node.op)](_eval_node(node.operand))
    if isinstance(node, ast.Name) and node.id in _CONSTS:
        return _CONSTS[node.id]
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in _FUNCS:
            raise ValueError("不支持的函数")
        if node.keywords:
            raise ValueError("函数不支持关键字参数")
        args = [_eval_node(arg) for arg in node.args]
        if node.func.id == "pow" and len(args) >= 2 and abs(args[1]) > MAX_POWER:
            raise ValueError(f"指数绝对值不能超过 {MAX_POWER}")
        if node.func.id == "factorial" and args and args[0] > 1000:
            raise ValueError("factorial 参数不能超过 1000")
        return _FUNCS[node.func.id](*args)
    raise ValueError("表达式包含不支持的语法")


async def calculate(arguments: dict[str, Any]) -> Any:
    expression = str(arguments.get("expression", "")).strip()
    if not expression:
        raise ValueError("expression 不能为空")
    if len(expression) > MAX_EXPRESSION_LENGTH:
        raise ValueError("表达式过长")
    expected_raw = arguments.get("expected")
    if expected_raw is not None and (
        isinstance(expected_raw, bool) or not isinstance(expected_raw, (int, float))
    ):
        raise ValueError("expected 必须是数字")
    tolerance_raw = arguments.get("tolerance", 1e-9)
    if isinstance(tolerance_raw, bool) or not isinstance(tolerance_raw, (int, float)):
        raise ValueError("tolerance 必须是数字")
    tolerance = float(tolerance_raw)
    if not 0 <= tolerance <= 1:
        raise ValueError("tolerance 必须在 0 到 1 之间")
    normalized = _PERCENT.sub(r"(\1/100)", expression)
    tree = ast.parse(normalized, mode="eval")
    value = _eval_node(tree)
    if isinstance(value, float) and (math.isinf(value) or math.isnan(value)):
        raise ValueError("计算结果不是有限数值")
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    result: dict[str, Any] = {"expression": expression, "value": value}
    if expected_raw is not None:
        difference = abs(float(value) - float(expected_raw))
        result.update(
            {
                "expected": expected_raw,
                "difference": difference,
                "tolerance": tolerance,
                "matched": difference <= tolerance,
            }
        )
    return result


def build_tool() -> ToolDefinition:
    return ToolDefinition(
        name="calculator",
        description=(
            "执行数学表达式计算：四则运算、幂、取模、百分比（如 200*15%）、"
            "根号、指数、对数与常用三角函数。传入 expected 时会校验计算结果是否"
            "在容差内，用于核对公式或手算结果。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "expression": {
                    "type": "string",
                    "maxLength": MAX_EXPRESSION_LENGTH,
                    "description": (
                        "数学表达式，例如 (12*7+5)/3、sqrt(2)、log(8,2)、200*15%"
                    ),
                },
                "expected": {
                    "type": ["number", "null"],
                    "description": "可选：待校验的预期结果；填写后返回 matched 与 difference。",
                },
                "tolerance": {
                    "type": "number",
                    "minimum": 0,
                    "maximum": 1,
                    "default": 1e-9,
                    "description": "校验容差，默认 1e-9。",
                },
            },
            "required": ["expression"],
            "additionalProperties": False,
        },
        handler=calculate,
        timeout_seconds=3.0,
        category="math",
        risk_level="low",
        security_level="safe",
        tags=["arithmetic", "math"],
    )


def error_result(message: str) -> ToolResult:
    return ToolResult(ok=False, error=message)
