"""测试失败归因：9 类可复核原因与优化建议。

输入全部来自真实运行证据：质量检查问题、教学计划告警、Agent 发言、工具调用、
停止原因与学生记忆失败事件。归因只做规则匹配，不调用模型，不修改 Prompt、
人格或 Agent 权限；所有建议都要求人工审核且 ``auto_apply=false``。
"""

from __future__ import annotations

from difflib import SequenceMatcher
from typing import Any

FAILURE_LABELS = (
    "knowledge_error",
    "retrieval_miss",
    "planning_error",
    "agent_selection_error",
    "tool_error",
    "memory_error",
    "collaboration_error",
    "format_error",
    "budget_or_latency",
)

LABEL_TITLES = {
    "knowledge_error": "知识错误或来源不实",
    "retrieval_miss": "知识检索未命中或证据不足",
    "planning_error": "教学计划或策略不当",
    "agent_selection_error": "Agent 选择或分工不当",
    "tool_error": "工具或模型调用失败",
    "memory_error": "记忆缺失或错误注入",
    "collaboration_error": "多 Agent 协作失败",
    "format_error": "输出格式或引用不规范",
    "budget_or_latency": "预算、超时或性能问题",
}

SUGGESTIONS = {
    "knowledge_error": (
        "核对知识来源、页码与事实；重新检索已审核资料后再回答。",
        "knowledge",
    ),
    "retrieval_miss": (
        "补充课程资料或知识点索引；资料不足时在计划中明确说明。",
        "knowledge",
    ),
    "planning_error": (
        "复核问题分类、深度与策略选择，检查 Planner 回退原因。",
        "planner",
    ),
    "agent_selection_error": (
        "复核参与者与分工矩阵，确保不引入未选 Agent，也不遗漏计划参与者。",
        "planner",
    ),
    "tool_error": (
        "检查工具权限、超时与返回码；失败时要求 Agent 声明限制而不是编造结果。",
        "tools",
    ),
    "memory_error": (
        "检查学生记忆证据、课程隔离与过期清理，移除无证据或跨范围记忆。",
        "memory",
    ),
    "collaboration_error": (
        "减少重复发言，要求质疑必须归属并回应未决分歧。",
        "prompt",
    ),
    "format_error": (
        "按输出协议补齐来源标记、结构、图表或代码等必要产出。",
        "prompt",
    ),
    "budget_or_latency": (
        "压缩上下文、减少工具轮次，或调整任务预算与超时配置。",
        "runtime",
    ),
}

_QUALITY_LABELS = {
    "knowledge_citation_missing": ("format_error", 0.7),
    "artifact_missing": ("format_error", 0.7),
    "artifact_invalid": ("knowledge_error", 0.8),
    "redundant_response": ("collaboration_error", 0.75),
    "prerequisite_missing": ("planning_error", 0.75),
    "depth_mismatch": ("planning_error", 0.6),
    "citation_page_invalid": ("knowledge_error", 0.8),
}

_WARNING_LABELS = {
    "knowledge_points_unidentified": ("retrieval_miss", 0.7),
    "context_limited": ("retrieval_miss", 0.6),
    "course_profile_limited": ("retrieval_miss", 0.6),
    "scheduler_fallback": ("planning_error", 0.85),
    "no_agent_available": ("agent_selection_error", 0.85),
    "preference_conflict": ("planning_error", 0.55),
}

_BUDGET_HINTS = ("budget", "timeout", "max_turn", "deadline", "超时", "预算")


def _collect_quality_issues(quality_report: dict[str, Any] | None) -> list[dict]:
    if not isinstance(quality_report, dict):
        return []
    issues = quality_report.get("issues")
    if isinstance(issues, list):
        return [item for item in issues if isinstance(item, dict)]
    collected = []
    for check in quality_report.get("checks") or []:
        if not isinstance(check, dict):
            continue
        for issue in check.get("issues") or []:
            if isinstance(issue, dict):
                collected.append(issue)
    return collected


def _similar(left: str, right: str) -> float:
    return SequenceMatcher(None, left.strip(), right.strip()).ratio()


def attribute_failure(
    *,
    status: str = "completed",
    stop_reason: str | None = None,
    quality_report: dict[str, Any] | None = None,
    plan: dict[str, Any] | None = None,
    messages: list[dict[str, Any]] | None = None,
    tool_calls: list[dict[str, Any]] | None = None,
    memory_failures: list[str] | None = None,
    extra_warnings: list[str] | None = None,
) -> dict[str, Any]:
    evidence: dict[str, list[str]] = {}
    confidence: dict[str, float] = {}

    def add(code: str, score: float, reason: str) -> None:
        if code not in FAILURE_LABELS:
            return
        evidence.setdefault(code, [])
        if reason and reason not in evidence[code]:
            evidence[code].append(reason)
        confidence[code] = max(confidence.get(code, 0.0), float(score))

    issues = _collect_quality_issues(quality_report)
    for issue in issues:
        code = str(issue.get("code") or "")
        mapped = _QUALITY_LABELS.get(code)
        if mapped:
            add(mapped[0], mapped[1], f"质量检查：{code}")
        else:
            add("format_error", 0.4, f"未分类质量问题：{code or 'unknown'}")

    plan = plan or {}
    warnings = list(plan.get("warnings") or []) + list(extra_warnings or [])
    for warning in warnings:
        mapped = _WARNING_LABELS.get(str(warning))
        if mapped:
            add(mapped[0], mapped[1], f"教学计划告警：{warning}")
    if plan.get("scheduler_fallback"):
        add("planning_error", 0.85, "Planner 异常，已回退旧轮转调度")

    planned_agents = {
        str(item.get("agent_id"))
        for item in plan.get("agents") or []
        if isinstance(item, dict) and item.get("agent_id")
    }
    spoken_agents = {
        str(item.get("agent_id"))
        for item in (messages or [])
        if isinstance(item, dict) and item.get("agent_id")
    }
    if planned_agents and spoken_agents:
        if spoken_agents - planned_agents:
            add(
                "agent_selection_error",
                0.85,
                f"计划外 Agent 发言：{sorted(spoken_agents - planned_agents)}",
            )
        missing = planned_agents - spoken_agents
        if missing:
            add(
                "agent_selection_error",
                0.55,
                f"计划参与者未发言：{sorted(missing)}",
            )

    failed_tools = []
    for call in tool_calls or []:
        if not isinstance(call, dict):
            continue
        state = str(call.get("status") or call.get("outcome") or "").lower()
        if (
            call.get("success") is False
            or state in {"failed", "error", "timeout"}
            or call.get("error")
        ):
            failed_tools.append(str(call.get("name") or call.get("tool") or "unknown"))
    if failed_tools:
        add("tool_error", 0.8, f"工具调用失败：{sorted(set(failed_tools))}")

    reason_text = str(stop_reason or "").lower()
    if any(hint in reason_text for hint in _BUDGET_HINTS):
        add("budget_or_latency", 0.8, f"停止原因：{stop_reason}")
    elif reason_text == "participant_violation":
        add("agent_selection_error", 0.9, "调度到非参与者")
    elif reason_text in {"model_error", "tool_error"}:
        add("tool_error", 0.8, f"停止原因：{stop_reason}")
    elif reason_text == "synthesis_failed":
        add("collaboration_error", 0.75, "最终整合失败")

    if memory_failures:
        add("memory_error", 0.7, f"记忆异常：{sorted(set(memory_failures))}")

    contents = [
        str(item.get("content") or "")
        for item in (messages or [])
        if isinstance(item, dict) and str(item.get("content") or "").strip()
    ]
    for index, left in enumerate(contents):
        for right in contents[index + 1 :]:
            if len(left) >= 30 and _similar(left, right) >= 0.9:
                add("collaboration_error", 0.7, "检测到高度重复的 Agent 发言")
                break

    if not contents and status in {"failed", "error"} and "budget_or_latency" not in confidence:
        add("agent_selection_error", 0.6, "任务失败且没有任何 Agent 发言")

    labels = [
        {
            "code": code,
            "title": LABEL_TITLES[code],
            "confidence": round(confidence[code], 3),
            "evidence": evidence[code],
        }
        for code in FAILURE_LABELS
        if code in confidence
    ]
    labels.sort(key=lambda item: item["confidence"], reverse=True)

    suggestions = []
    for item in labels:
        text, target = SUGGESTIONS[item["code"]]
        suggestions.append(
            {
                "label": item["code"],
                "target": target,
                "suggestion": text,
                "requires_human_review": True,
                "auto_apply": False,
            }
        )

    needs_manual_review = status in {"failed", "error"} and not labels
    summary = (
        "未发现可归因证据，需要人工复核"
        if needs_manual_review
        else "；".join(
            f"{item['title']}（{item['confidence']:.2f}）" for item in labels[:3]
        )
        or "未发现失败证据"
    )
    return {
        "labels": labels,
        "primary": labels[0]["code"] if labels else None,
        "issue_count": len(issues),
        "suggestions": suggestions,
        "needs_manual_review": needs_manual_review,
        "summary": summary,
        "auto_apply": False,
    }
