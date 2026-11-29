"""Skill 质量规则的构造助手，供领域 Skill 模块复用。

规则结构在 app/skills/evaluator.py 中被机器执行，只校验结构完整性，
不代表事实正确。
"""

from __future__ import annotations

from typing import Any


def required(field: str, message: str) -> dict[str, Any]:
    return {"type": "required_field", "field": field, "message": message}


def min_items(field: str, minimum: int, message: str) -> dict[str, Any]:
    return {"type": "min_items", "field": field, "min": minimum, "message": message}


def min_length(field: str, minimum: int, message: str) -> dict[str, Any]:
    return {"type": "min_length", "field": field, "min": minimum, "message": message}


def required_any(fields: list[str], message: str) -> dict[str, Any]:
    return {"type": "required_any", "fields": fields, "message": message}
