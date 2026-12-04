"""测试评估记录、失败归因与能力版本快照。"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import func, or_, select

from app.agents.registry import registry
from app.models import (
    CapabilityVersionSnapshot,
    EvaluationRecord,
    TeachingExperience,
)
from app.services.failure_attribution import attribute_failure
from app.services.teaching_planner import PLANNER_VERSION
from app.tools.registry import tool_registry

AGENT_IDS = ("alex", "mia", "ethan")


def _hash(value: Any) -> str:
    canonical = json.dumps(
        value, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def _experience_stats(db, *, school_id: str) -> dict[str, Any]:
    total = await db.scalar(
        select(func.count()).select_from(TeachingExperience).where(
            TeachingExperience.school_id == school_id
        )
    )
    active = await db.scalar(
        select(func.count()).select_from(TeachingExperience).where(
            TeachingExperience.school_id == school_id,
            TeachingExperience.status == "active",
        )
    )
    latest = await db.scalar(
        select(func.max(TeachingExperience.updated_at)).where(
            TeachingExperience.school_id == school_id
        )
    )
    return {
        "count": int(total or 0),
        "active_count": int(active or 0),
        "latest_updated_at": latest.isoformat() if latest else None,
    }


async def create_version_snapshot(
    db,
    *,
    school_id: str,
    label: str,
    test_set_version: str = "unknown",
    created_by: str | None = None,
    note: str | None = None,
    supersedes_id: str | None = None,
) -> CapabilityVersionSnapshot:
    """记录当前 Prompt / 模型 / Planner / 工具 / 经验库 / 测试集版本。"""
    prompts: dict[str, Any] = {}
    models: dict[str, Any] = {}
    for agent_id in AGENT_IDS:
        profile = registry.get(agent_id)
        content = profile.system_prompt
        prompts[agent_id] = {
            "version": _hash(content)[:16],
            "path": profile.system_prompt_path,
            "content": content,
        }
        models[agent_id] = {
            "model": profile.runtime.model,
            "temperature": profile.runtime.temperature,
            "max_output_tokens": profile.runtime.max_output_tokens,
        }
    tools = {
        tool.name: {
            "version": tool.version,
            "schema_hash": _hash(tool.parameters)[:16],
            "risk_level": tool.risk_level,
            "security_level": tool.security_level,
        }
        for tool in tool_registry.all()
    }
    experience = await _experience_stats(db, school_id=school_id)
    payload: dict[str, Any] = {
        "prompts": prompts,
        "models": models,
        "planner": {"version": PLANNER_VERSION},
        "tools": tools,
        "experience": experience,
        "test_set": {"version": test_set_version},
    }
    payload["component_hashes"] = {
        "prompts": _hash(prompts),
        "models": _hash(models),
        "planner": _hash(payload["planner"]),
        "tools": _hash(tools),
        "experience": _hash(experience),
        "test_set": _hash(payload["test_set"]),
    }
    row = CapabilityVersionSnapshot(
        school_id=school_id,
        label=label,
        snapshot_hash=_hash(payload),
        payload=payload,
        status="recorded",
        supersedes_id=supersedes_id,
        note=note,
        created_by=created_by,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


def serialize_snapshot(row: CapabilityVersionSnapshot) -> dict[str, Any]:
    return {
        "id": row.id,
        "school_id": row.school_id,
        "label": row.label,
        "snapshot_hash": row.snapshot_hash,
        "status": row.status,
        "created_by": row.created_by,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "component_hashes": (row.payload or {}).get("component_hashes", {}),
    }


async def diff_snapshots(
    db, *, old_snapshot_id: str, new_snapshot_id: str
) -> dict[str, Any]:
    old = await db.get(CapabilityVersionSnapshot, old_snapshot_id)
    new = await db.get(CapabilityVersionSnapshot, new_snapshot_id)
    if old is None or new is None:
        raise ValueError("版本快照不存在")
    old_hashes = (old.payload or {}).get("component_hashes", {})
    new_hashes = (new.payload or {}).get("component_hashes", {})
    names = sorted(set(old_hashes) | set(new_hashes))
    changed = [name for name in names if old_hashes.get(name) != new_hashes.get(name)]
    return {
        "old_snapshot_id": old.id,
        "new_snapshot_id": new.id,
        "changed": changed,
        "details": {
            name: {
                "old": old_hashes.get(name),
                "new": new_hashes.get(name),
            }
            for name in changed
        },
    }


async def rollback_plan(db, *, snapshot_id: str) -> dict[str, Any]:
    """返回回滚所需的确切版本内容；不自动应用。"""
    row = await db.get(CapabilityVersionSnapshot, snapshot_id)
    if row is None:
        raise ValueError("版本快照不存在")
    return {
        "snapshot_id": row.id,
        "label": row.label,
        "snapshot_hash": row.snapshot_hash,
        "components": row.payload or {},
        "auto_apply": False,
        "requires_human_review": True,
        "message": (
            "回滚需要人工审核后应用；系统不会自动修改 Prompt、人格或 Agent 配置。"
        ),
    }


async def create_evaluation(
    db,
    *,
    school_id: str,
    case_id: str,
    status: str,
    course_id: str | None = None,
    case_title: str | None = None,
    source: str = "manual",
    task_id: str | None = None,
    conversation_id: str | None = None,
    quality_report: dict[str, Any] | None = None,
    plan: dict[str, Any] | None = None,
    messages: list[dict[str, Any]] | None = None,
    tool_calls: list[dict[str, Any]] | None = None,
    stop_reason: str | None = None,
    memory_failures: list[str] | None = None,
    extra_warnings: list[str] | None = None,
    metrics: dict[str, Any] | None = None,
    case_payload: dict[str, Any] | None = None,
    version_snapshot_id: str | None = None,
    notes: str | None = None,
    created_by: str | None = None,
    # 第六轮逐用例评测字段（迁移 f6a7b8c9d0e1 新增列）。
    category: str | None = None,
    mode: str | None = None,
    actual_plan: dict[str, Any] | None = None,
    actual_output: str | None = None,
    tool_trace: list[dict[str, Any]] | None = None,
    rule_scores: dict[str, Any] | None = None,
    judge_scores: dict[str, Any] | None = None,
    review_status: str = "pending",
    version_set: dict[str, Any] | None = None,
    model_name: str | None = None,
    latency_ms: int | None = None,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    extra_labels: list[str] | None = None,
) -> EvaluationRecord:
    if not str(case_id or "").strip():
        raise ValueError("评估必须提供 case_id")
    attribution = attribute_failure(
        status=status,
        stop_reason=stop_reason,
        quality_report=quality_report,
        plan=plan,
        messages=messages,
        tool_calls=tool_calls,
        memory_failures=memory_failures,
        extra_warnings=extra_warnings,
    )
    labels = sorted(
        {item["code"] for item in attribution["labels"]} | set(extra_labels or [])
    )
    if status == "passed":
        passed = True
    elif status in {"failed", "error"}:
        passed = False
    else:
        passed = attribution["issue_count"] == 0 and not labels
    row = EvaluationRecord(
        school_id=school_id,
        course_id=course_id,
        task_id=task_id,
        conversation_id=conversation_id,
        case_id=str(case_id).strip(),
        case_title=case_title,
        category=category,
        mode=mode,
        source=source,
        status=status,
        passed=passed,
        issue_count=attribution["issue_count"],
        failure_labels=labels,
        attribution=attribution,
        suggestions=attribution["suggestions"],
        quality_report=quality_report,
        case_payload=case_payload or {},
        metrics=metrics or {},
        context={
            "plan": plan or {},
            "stop_reason": stop_reason,
            "memory_failures": memory_failures or [],
            "extra_warnings": extra_warnings or [],
        },
        actual_plan=actual_plan,
        actual_output=actual_output,
        tool_trace=tool_trace or [],
        rule_scores=rule_scores or {},
        judge_scores=judge_scores or {},
        review_status=review_status,
        version_set=version_set or {},
        model_name=model_name,
        latency_ms=latency_ms,
        prompt_tokens=max(0, int(prompt_tokens or 0)),
        completion_tokens=max(0, int(completion_tokens or 0)),
        version_snapshot_id=version_snapshot_id,
        notes=notes,
        created_by=created_by,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


def serialize_evaluation(row: EvaluationRecord) -> dict[str, Any]:
    return {
        "id": row.id,
        "school_id": row.school_id,
        "course_id": row.course_id,
        "task_id": row.task_id,
        "case_id": row.case_id,
        "case_title": row.case_title,
        "source": row.source,
        "status": row.status,
        "passed": row.passed,
        "issue_count": row.issue_count,
        "failure_labels": list(row.failure_labels or []),
        "attribution": row.attribution or {},
        "suggestions": list(row.suggestions or []),
        "metrics": row.metrics or {},
        "category": row.category,
        "mode": row.mode,
        "actual_plan": row.actual_plan or {},
        "actual_output": row.actual_output,
        "tool_trace": list(row.tool_trace or []),
        "rule_scores": row.rule_scores or {},
        "judge_scores": row.judge_scores or {},
        "review_status": row.review_status,
        "version_set": row.version_set or {},
        "model_name": row.model_name,
        "latency_ms": row.latency_ms,
        "prompt_tokens": row.prompt_tokens,
        "completion_tokens": row.completion_tokens,
        "version_snapshot_id": row.version_snapshot_id,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


async def list_evaluations(
    db,
    *,
    school_id: str,
    course_id: str | None = None,
    limit: int = 10,
) -> list[EvaluationRecord]:
    conditions = [EvaluationRecord.school_id == school_id]
    if course_id:
        conditions.append(
            or_(
                EvaluationRecord.course_id == course_id,
                EvaluationRecord.course_id.is_(None),
            )
        )
    return list(
        (
            await db.execute(
                select(EvaluationRecord)
                .where(*conditions)
                .order_by(EvaluationRecord.created_at.desc())
                .limit(max(1, min(limit, 50)))
            )
        )
        .scalars()
        .all()
    )


async def create_candidate_from_evaluation(
    db,
    evaluation: EvaluationRecord,
    *,
    created_by: str | None = None,
):
    """把失败评估转成候选经验；绝不自动升级为 active。"""
    labels = (evaluation.attribution or {}).get("labels") or []
    if evaluation.passed or not labels:
        return None
    plan = (evaluation.context or {}).get("plan") or {}
    primary = labels[0]
    strategies = [
        str(item) for item in (plan.get("strategies") or []) if isinstance(item, str)
    ]
    agents = [
        str(item.get("agent_id"))
        for item in (plan.get("agents") or [])
        if isinstance(item, dict) and item.get("agent_id") in AGENT_IDS
    ]
    points = [
        str(item) for item in (plan.get("knowledge_points") or []) if isinstance(item, str)
    ]
    knowledge_point_id = points[0] if points else None
    scope = (
        "knowledge_point"
        if knowledge_point_id
        else ("course" if evaluation.course_id else "global")
    )
    suggestion_text = "；".join(
        item.get("suggestion", "")
        for item in (evaluation.suggestions or [])[:3]
        if item.get("suggestion")
    )
    from app.services.teaching_experience_service import create_candidate

    return await create_candidate(
        db,
        school_id=evaluation.school_id,
        course_id=evaluation.course_id,
        knowledge_point_id=knowledge_point_id,
        title=f"失败模式：{primary['title']}",
        content=suggestion_text or "需要人工复核该失败模式并补充教学策略。",
        problem_pattern=str(primary["title"]),
        possible_cause="；".join(primary.get("evidence") or []) or None,
        trigger_conditions=[item["code"] for item in labels],
        recommended_strategies=strategies,
        recommended_agents=agents,
        verification_method=(
            "用同一测试集用例复测，并在至少两个不同用例通过后由人工确认"
        ),
        source_case_id=evaluation.case_id,
        scope=scope,
        evidence=(
            f"评测记录 {evaluation.id}："
            f"{(evaluation.attribution or {}).get('summary', '')}"
        ),
        confidence=0.5,
        created_by=created_by,
    )
