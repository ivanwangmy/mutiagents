"""答案质量检查工具：复用规则质量检查，不生成教学评分。

只做可复核的规则判断（来源标注、先修提及、重复内容、图表/代码产出、
课件页码白名单）。``depth_match`` 需要独立模型评价，规则层明确返回
``skipped``，本工具不会伪造评分或修改回答。
"""

from __future__ import annotations

from typing import Any

from app.services.quality_checker import run_quality_checks
from app.tools.base import ToolDefinition

_NAME = "answer_quality_check"

_CHECKS = (
    "knowledge_citation",
    "prerequisite_mentioned",
    "no_duplicate",
    "artifact_required",
    "no_hallucination",
    "depth_match",
)
_DEFAULT_CHECKS = (
    "knowledge_citation",
    "prerequisite_mentioned",
    "no_duplicate",
    "artifact_required",
    "no_hallucination",
)
_MAX_MESSAGES = 20

_PARAMETERS: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "answer": {
            "type": ["string", "null"],
            "maxLength": 8000,
            "description": "待检查的单个回答；与 messages 二选一。",
        },
        "messages": {
            "type": ["array", "null"],
            "maxItems": _MAX_MESSAGES,
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": ["string", "null"]},
                    "message_type": {"type": ["string", "null"]},
                    "content": {"type": "string", "maxLength": 8000},
                },
                "required": ["content"],
                "additionalProperties": True,
            },
            "description": "多 Agent 发言列表；每项至少包含 content。",
        },
        "plan": {
            "type": ["object", "null"],
            "additionalProperties": True,
            "description": "可选教学计划快照（strategies、prerequisite_diagnosis、plan_id）。",
        },
        "available_pages": {
            "type": ["array", "null"],
            "maxItems": 500,
            "items": {"type": "integer", "minimum": 1},
            "description": "可选：当前课件可用页码，用于校验引用页码是否存在。",
        },
        "checks": {
            "type": ["array", "null"],
            "maxItems": len(_CHECKS),
            "items": {"type": "string", "enum": list(_CHECKS)},
            "description": "要执行的检查项；省略时使用默认规则集合。",
        },
    },
    "required": [],
}

_GUIDANCE = [
    "本工具只做可复核的规则检查，不给教学评分，也不修改回答。",
    "depth_match 需要独立模型评价，规则层返回 skipped，不得把 skipped 当作通过。",
    "no_hallucination 只在提供 available_pages 时执行；没有页码数据时返回 skipped。",
]


def _normalize_messages(arguments: dict[str, Any]) -> list[dict[str, Any]]:
    raw_messages = arguments.get("messages")
    messages: list[dict[str, Any]] = []
    if isinstance(raw_messages, list):
        for index, item in enumerate(raw_messages[:_MAX_MESSAGES], start=1):
            if not isinstance(item, dict):
                continue
            content = str(item.get("content") or "")
            if not content.strip():
                continue
            messages.append(
                {
                    "id": str(item.get("id") or f"m{index}"),
                    "message_type": str(item.get("message_type") or "response"),
                    "content": content,
                }
            )
    if messages:
        return messages
    answer = str(arguments.get("answer") or "").strip()
    if not answer:
        raise ValueError("必须提供非空的 answer 或 messages")
    return [{"id": "answer", "message_type": "response", "content": answer}]


async def _handler(arguments: dict[str, Any]) -> dict[str, Any]:
    messages = _normalize_messages(arguments)

    raw_checks = arguments.get("checks")
    checks = list(raw_checks) if isinstance(raw_checks, list) and raw_checks else list(
        _DEFAULT_CHECKS
    )
    invalid = [check for check in checks if check not in _CHECKS]
    if invalid:
        raise ValueError(f"不支持的检查项：{', '.join(str(item) for item in invalid)}")

    plan = arguments.get("plan")
    if plan is not None and not isinstance(plan, dict):
        raise ValueError("plan 必须是对象或 null")
    pages = arguments.get("available_pages")
    available_pages = None
    if isinstance(pages, list):
        available_pages = {int(page) for page in pages if isinstance(page, int) and page > 0}

    report = run_quality_checks(
        checks=checks,
        plan=plan or {},
        messages=messages,
        available_pages=available_pages,
    )
    skipped = [
        item["check"] for item in report.get("checks", []) if item.get("status") == "skipped"
    ]
    return {
        "ok": True,
        "unknown": False,
        "status": "passed" if report.get("issue_count", 0) == 0 else "issues_found",
        "issue_count": report.get("issue_count", 0),
        "skipped_checks": skipped,
        "report": report,
        "message": (
            "规则检查完成；本工具不做教学评分，也不会自动修改回答。"
            if report.get("issue_count", 0) == 0
            else "规则检查发现可复核的问题，请按 issues 修正或说明。"
        ),
        "guidance": _GUIDANCE,
    }


def build_tool() -> ToolDefinition:
    return ToolDefinition(
        name=_NAME,
        description=(
            "对单个回答或多 Agent 发言执行规则质量检查：来源标注、先修知识提及、"
            "重复内容、图表/代码产出与课件页码白名单。只返回可复核问题，不做教学评分；"
            "depth_match 需要独立模型评价时明确返回 skipped。"
            "Alex 用于校验最终回答，Mia 用于检查讲解是否遗漏结构或来源。"
        ),
        parameters=_PARAMETERS,
        handler=_handler,
        timeout_seconds=10,
        category="general",
        risk_level="low",
        security_level="safe",
        tags=["quality", "review", "citation", "artifact", "teaching"],
    )
