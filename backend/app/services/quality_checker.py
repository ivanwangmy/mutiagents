"""任务级教学质量检查（规则部分）。

只做可复核的规则检查，不做打分、不删除回答；问题写入 ``quality_report``，
供 finalize 阶段与审计使用。模型评价属于评测层，不在本模块。
"""

from __future__ import annotations

import difflib
from typing import Any

from app.security.timeutil import utcnow
from app.services.citation import verify_citation

DUPLICATE_THRESHOLD = 0.85
MIN_SUBSTANTIVE_CHARS = 30
SOURCE_MARKERS = ("来源", "页", "知识库", "培养方案", "教材", "资料", "模型解释")
ARTIFACT_MARKERS = ("```", "图", "曲线", "表格", "代码")
SPEAKING_TYPES = {
    "response",
    "challenge",
    "message",
    "request_help",
    "handoff",
    "conclusion",
}


def _content(message: dict[str, Any]) -> str:
    return str(message.get("content") or "")


def _gap_names(plan: dict[str, Any]) -> list[str]:
    names: list[str] = []
    for item in plan.get("prerequisite_diagnosis") or []:
        name = item.get("point_name")
        if name and item.get("diagnosis") in {"struggling", "missing"}:
            names.append(str(name))
    return names


def _check_knowledge_citation(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    for message in messages:
        text = _content(message)
        if len(text) < MIN_SUBSTANTIVE_CHARS:
            continue
        if any(marker in text for marker in SOURCE_MARKERS):
            continue
        issues.append(
            {
                "code": "knowledge_citation_missing",
                "message_id": message.get("id"),
                "detail": "发言涉及知识事实但未标注来源或模型解释",
            }
        )
    return issues


def _check_prerequisite(
    plan: dict[str, Any], messages: list[dict[str, Any]]
) -> list[dict[str, Any]] | None:
    names = _gap_names(plan)
    if not names:
        return None
    joined = " ".join(_content(message) for message in messages)
    return [
        {
            "code": "prerequisite_not_mentioned",
            "detail": f"未提到需要补齐的先修知识：{name}",
        }
        for name in names
        if name not in joined
    ]


def _check_duplicates(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    for index, current in enumerate(messages):
        text = _content(current)
        if len(text) < MIN_SUBSTANTIVE_CHARS:
            continue
        for previous in messages[:index]:
            other = _content(previous)
            if len(other) < MIN_SUBSTANTIVE_CHARS:
                continue
            ratio = difflib.SequenceMatcher(None, text, other).ratio()
            if ratio > DUPLICATE_THRESHOLD:
                issues.append(
                    {
                        "code": "redundant_response",
                        "message_id": current.get("id"),
                        "detail": f"与 {previous.get('id')} 重复度 {ratio:.2f}",
                    }
                )
                break
    return issues


def _check_artifact(
    plan: dict[str, Any], messages: list[dict[str, Any]]
) -> list[dict[str, Any]] | None:
    strategies = set(plan.get("strategies") or [])
    if not strategies & {"graphical_analysis", "code_experiment"}:
        return None
    joined = " ".join(_content(message) for message in messages)
    if any(marker in joined for marker in ARTIFACT_MARKERS):
        return []
    return [
        {
            "code": "missing_artifact",
            "detail": "计划要求图表或代码产出，但本轮发言中没有对应内容",
        }
    ]


def _check_citation_pages(
    messages: list[dict[str, Any]], available_pages: set[int] | None
) -> list[dict[str, Any]] | None:
    if available_pages is None:
        return None
    issues: list[dict[str, Any]] = []
    for message in messages:
        verdict = verify_citation(_content(message), available_pages)
        if not verdict.ok:
            issues.append(
                {
                    "code": "artifact_invalid",
                    "message_id": message.get("id"),
                    "detail": f"引用了课件中不存在的页码：{verdict.invalid}",
                }
            )
    return issues


def run_quality_checks(
    *,
    checks: list[str],
    plan: dict[str, Any],
    messages: list[dict[str, Any]],
    available_pages: set[int] | None = None,
) -> dict[str, Any]:
    """执行计划中的质量检查，返回可持久化的报告。"""
    speaking = [
        message
        for message in messages
        if message.get("message_type") in SPEAKING_TYPES
    ]
    results: list[dict[str, Any]] = []
    all_issues: list[dict[str, Any]] = []

    for check in checks:
        if check == "knowledge_citation":
            issues: list[dict[str, Any]] | None = _check_knowledge_citation(speaking)
        elif check == "prerequisite_mentioned":
            issues = _check_prerequisite(plan, speaking)
        elif check == "no_duplicate":
            issues = _check_duplicates(speaking) if len(speaking) >= 2 else None
        elif check == "artifact_required":
            issues = _check_artifact(plan, speaking)
        elif check == "no_hallucination":
            issues = _check_citation_pages(speaking, available_pages)
        elif check == "depth_match":
            # 深度匹配需要独立模型评价，规则层不伪造结论。
            issues = None
        else:
            issues = None

        if issues is None:
            results.append(
                {"check": check, "status": "skipped", "issues": [], "reason": "no_applicable_data"}
            )
            continue
        status = "passed" if not issues else "failed"
        results.append({"check": check, "status": status, "issues": issues})
        all_issues.extend({"check": check, **issue} for issue in issues)

    return {
        "plan_id": plan.get("plan_id"),
        "created_at": utcnow().isoformat(),
        "message_count": len(speaking),
        "checks": results,
        "issues": all_issues,
        "issue_count": len(all_issues),
    }
