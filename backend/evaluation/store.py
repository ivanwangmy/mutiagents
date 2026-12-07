"""评测结果持久化：把一次用例运行写入 evaluation_records。

只写真实运行产生的数据；blocked / judge_failed 也如实落库，不用默认分补齐。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from app.models import EvaluationRecord
from app.services import evaluation_service


async def save_case_result(
    db,
    *,
    school_id: str,
    case: dict[str, Any],
    mode: str,
    status: str,
    actual_plan: dict[str, Any] | None,
    actual_output: str,
    messages: list[dict[str, Any]],
    tool_trace: list[dict[str, Any]],
    rule_report: dict[str, Any] | None,
    judge_result: dict[str, Any] | None,
    model_diagnostics: list[dict[str, Any]] | None = None,
    knowledge_trace: list[dict[str, Any]] | None = None,
    citation_audit: dict[str, Any] | None = None,
    task: Any | None = None,
    latency_ms: int | None = None,
    version_set: dict[str, Any] | None = None,
    version_snapshot_id: str | None = None,
    model_name: str | None = None,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    notes: str | None = None,
    source: str = "regression",
    created_by: str | None = None,
) -> EvaluationRecord:
    rule_report = rule_report or {}
    judge_result = judge_result or {}
    extra_labels = list(rule_report.get("failure_labels") or [])
    judge_status = str(judge_result.get("status") or "")
    review_status = "pending"
    if judge_status in {"judge_failed", "blocked"} or rule_report.get("review_required"):
        review_status = "pending"

    judge_usage = judge_result.get("usage") or {}
    metrics = {
        "elapsed_seconds": round((latency_ms or 0) / 1000, 3) if latency_ms else None,
        "messages": len(messages),
        "tool_calls": len(tool_trace),
        "rule_total_score": rule_report.get("total_score"),
        "judge_weighted_score": judge_result.get("weighted_score"),
        "judge_status": judge_status or None,
        "rule_skipped": (rule_report.get("summary") or {}).get("skipped"),
        # 独立评分消耗单独记账，不混入任务预算，便于成本对比时分别统计。
        "judge_prompt_tokens": int(judge_usage.get("prompt_tokens") or 0),
        "judge_completion_tokens": int(judge_usage.get("completion_tokens") or 0),
        "model_diagnostics": model_diagnostics or [],
        "knowledge_trace": knowledge_trace or [],
        "citation_audit": citation_audit or {},
    }
    case_payload = {
        "category": case.get("category"),
        "course_profile": case.get("course_profile"),
        "expected_problem_type": case.get("expected_problem_type"),
        "expected_strategies": case.get("expected_strategies"),
        "expected_prerequisites": case.get("expected_prerequisites"),
        "expected_knowledge_points": case.get("expected_knowledge_points"),
        "expected_agents": case.get("expected_agents"),
        "expected_artifacts": case.get("expected_artifacts"),
        "tags": case.get("tags"),
    }
    return await evaluation_service.create_evaluation(
        db,
        school_id=school_id,
        case_id=str(case["case_id"]),
        case_title=str(case.get("user_input") or "")[:200],
        status=status,
        course_id=None,
        source=source,
        task_id=getattr(task, "id", None),
        conversation_id=getattr(task, "conversation_id", None),
        quality_report=(getattr(task, "quality_report", None) if status == "completed" else None),
        plan=actual_plan or {},
        messages=messages,
        tool_calls=tool_trace,
        stop_reason=getattr(task, "stop_reason", None),
        metrics=metrics,
        case_payload=case_payload,
        version_snapshot_id=version_snapshot_id,
        notes=notes,
        created_by=created_by,
        category=case.get("category"),
        mode=mode,
        actual_plan=actual_plan,
        actual_output=actual_output,
        tool_trace=tool_trace,
        rule_scores=rule_report,
        judge_scores=judge_result,
        review_status=review_status,
        version_set=version_set or {},
        model_name=model_name,
        latency_ms=latency_ms,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        extra_labels=extra_labels,
    )


async def list_case_results(
    db,
    *,
    school_id: str,
    mode: str | None = None,
    case_ids: list[str] | None = None,
) -> list[EvaluationRecord]:
    conditions = [EvaluationRecord.school_id == school_id]
    if mode:
        conditions.append(EvaluationRecord.mode == mode)
    if case_ids:
        conditions.append(EvaluationRecord.case_id.in_(case_ids))
    rows = await db.execute(
        select(EvaluationRecord)
        .where(*conditions)
        .order_by(EvaluationRecord.created_at.asc())
    )
    return list(rows.scalars().all())
