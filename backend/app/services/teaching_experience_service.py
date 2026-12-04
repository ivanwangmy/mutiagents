"""教学经验库：结构化经验、生命周期、验证记录与检索过滤。

生命周期严格区分：

``candidate`` → ``validated`` → ``active`` → ``deprecated``

- 候选经验不能直接进入教学上下文；
- 单个用例通过只能累计一次验证，不能直接把经验升级为 active；
- active 需要达到最小验证次数并由人工确认；
- 过期或已废弃经验不会被检索；
- 其他课程的经验即使共享知识点，也不会混入当前课程。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import or_, select, update

from app.core.config import settings
from app.models import TeachingExperience, TeachingExperienceValidation

EXPERIENCE_STATUSES = ("candidate", "validated", "active", "deprecated")
EXPERIENCE_SCOPES = ("global", "course", "knowledge_point")
RETRIEVABLE_STATUSES = ("active",)
VALID_AGENT_IDS = {"alex", "mia", "ethan"}


class ExperienceStateError(ValueError):
    """经验状态流转不合法。"""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def serialize_experience(row: TeachingExperience) -> dict[str, Any]:
    return {
        "id": row.id,
        "school_id": row.school_id,
        "course_id": row.course_id,
        "knowledge_point_id": row.knowledge_point_id,
        "agent_id": row.agent_id,
        "title": row.title,
        "content": row.content,
        "trigger_conditions": list(row.trigger_conditions or []),
        "problem_pattern": row.problem_pattern,
        "possible_cause": row.possible_cause,
        "recommended_strategies": list(row.recommended_strategies or []),
        "recommended_agents": list(row.recommended_agents or []),
        "verification_method": row.verification_method,
        "source_case_id": row.source_case_id,
        "validation_count": row.validation_count,
        "scope": row.scope,
        "version": row.version,
        "supersedes_id": row.supersedes_id,
        "expires_at": row.expires_at.isoformat() if row.expires_at else None,
        "last_verified_at": (
            row.last_verified_at.isoformat() if row.last_verified_at else None
        ),
        "deprecated_reason": row.deprecated_reason,
        "evidence": row.evidence,
        "confidence": row.confidence,
        "status": row.status,
        "source_task_id": row.source_task_id,
    }


def _validate_scope(
    *, scope: str, course_id: str | None, knowledge_point_id: str | None
) -> None:
    if scope not in EXPERIENCE_SCOPES:
        raise ValueError(f"不支持的经验适用范围：{scope}")
    if scope == "course" and not course_id:
        raise ValueError("课程级经验必须指定 course_id")
    if scope == "knowledge_point" and not knowledge_point_id:
        raise ValueError("知识点级经验必须指定 knowledge_point_id")


async def create_candidate(
    db,
    *,
    school_id: str,
    title: str,
    content: str,
    course_id: str | None = None,
    knowledge_point_id: str | None = None,
    agent_id: str | None = None,
    problem_pattern: str | None = None,
    possible_cause: str | None = None,
    trigger_conditions: list[str] | None = None,
    recommended_strategies: list[str] | None = None,
    recommended_agents: list[str] | None = None,
    verification_method: str | None = None,
    source_case_id: str | None = None,
    scope: str = "knowledge_point",
    version: str = "v1",
    supersedes_id: str | None = None,
    evidence: str | None = None,
    confidence: float = 0.5,
    created_by: str | None = None,
    source_task_id: str | None = None,
    expires_at: datetime | None = None,
) -> TeachingExperience:
    if not school_id:
        raise ValueError("经验必须绑定学校")
    if not str(title or "").strip():
        raise ValueError("经验标题不能为空")
    if not str(content or "").strip():
        raise ValueError("经验内容不能为空")
    _validate_scope(
        scope=scope, course_id=course_id, knowledge_point_id=knowledge_point_id
    )
    if agent_id and agent_id not in VALID_AGENT_IDS:
        raise ValueError(f"不支持的经验执行者：{agent_id}")
    agents = [item for item in (recommended_agents or []) if item in VALID_AGENT_IDS]
    if len(agents) != len(recommended_agents or []):
        raise ValueError("推荐执行者只能是 alex / mia / ethan")

    row = TeachingExperience(
        school_id=school_id,
        course_id=course_id,
        knowledge_point_id=knowledge_point_id,
        agent_id=agent_id,
        title=str(title).strip()[:200],
        content=str(content).strip(),
        trigger_conditions=list(trigger_conditions or []),
        problem_pattern=problem_pattern,
        possible_cause=possible_cause,
        recommended_strategies=list(recommended_strategies or []),
        recommended_agents=agents,
        verification_method=verification_method,
        source_case_id=source_case_id,
        validation_count=0,
        scope=scope,
        version=version or "v1",
        supersedes_id=supersedes_id,
        expires_at=expires_at,
        evidence=evidence,
        confidence=min(max(float(confidence), 0.0), 1.0),
        status="candidate",
        source_task_id=source_task_id,
        created_by=created_by,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


async def validate_experience(
    db,
    *,
    experience_id: str,
    reviewer_id: str,
    note: str | None = None,
) -> TeachingExperience:
    """候选 → 已验证：必须有人工审核、证据与验证方法。"""
    row = await db.get(TeachingExperience, experience_id)
    if row is None:
        raise ExperienceStateError("经验不存在")
    if row.status != "candidate":
        raise ExperienceStateError(f"只有 candidate 经验可以审核，当前为 {row.status}")
    if not str(row.verification_method or "").strip():
        raise ExperienceStateError("缺少验证方法，不能标记为已验证")
    if not str(row.evidence or "").strip():
        raise ExperienceStateError("缺少证据，不能标记为已验证")
    if not reviewer_id:
        raise ExperienceStateError("必须记录审核人")
    now = _now()
    row.status = "validated"
    row.reviewed_by = reviewer_id
    row.reviewed_at = now
    row.last_verified_at = now
    if note:
        row.evidence = f"{row.evidence}\n审核备注：{note}"[:4000]
    await db.commit()
    await db.refresh(row)
    return row


async def record_validation(
    db,
    *,
    experience_id: str,
    case_id: str,
    passed: bool,
    verified_by: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    """记录一次用例验证；同一 case 对同一经验只计数一次。"""
    if not str(case_id or "").strip():
        raise ValueError("验证必须提供 case_id")
    row = await db.get(TeachingExperience, experience_id)
    if row is None:
        raise ExperienceStateError("经验不存在")
    if row.status not in {"candidate", "validated", "active"}:
        raise ExperienceStateError(f"当前状态 {row.status} 不接受新的验证")

    existing = (
        await db.execute(
            select(TeachingExperienceValidation).where(
                TeachingExperienceValidation.experience_id == experience_id,
                TeachingExperienceValidation.case_id == case_id,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return {
            "created": False,
            "validation": {
                "id": existing.id,
                "case_id": existing.case_id,
                "passed": existing.passed,
            },
            "experience": serialize_experience(row),
        }

    validation = TeachingExperienceValidation(
        school_id=row.school_id,
        experience_id=experience_id,
        case_id=str(case_id).strip(),
        passed=bool(passed),
        notes=notes,
        verified_by=verified_by,
    )
    db.add(validation)
    if passed:
        row.validation_count += 1
        row.last_verified_at = _now()
    await db.commit()
    await db.refresh(row)
    return {
        "created": True,
        "validation": {
            "id": validation.id,
            "case_id": validation.case_id,
            "passed": validation.passed,
        },
        "experience": serialize_experience(row),
    }


async def promote_to_active(
    db,
    *,
    experience_id: str,
    reviewer_id: str,
    note: str | None = None,
) -> TeachingExperience:
    """已验证 → 生效：需要足够的不同用例验证 + 人工确认 + 未过期。"""
    row = await db.get(TeachingExperience, experience_id)
    if row is None:
        raise ExperienceStateError("经验不存在")
    if row.status != "validated":
        raise ExperienceStateError(f"只有 validated 经验可以升级，当前为 {row.status}")
    if not reviewer_id:
        raise ExperienceStateError("升级为 active 必须由人工确认")
    if row.validation_count < settings.teaching_experience_min_validations:
        raise ExperienceStateError(
            f"验证次数不足：{row.validation_count}/"
            f"{settings.teaching_experience_min_validations}"
        )
    if row.expires_at is not None and row.expires_at <= _now():
        raise ExperienceStateError("经验已过期，不能升级为 active")
    row.status = "active"
    row.reviewed_by = reviewer_id
    row.reviewed_at = _now()
    if note:
        row.evidence = f"{row.evidence or ''}\n生效备注：{note}"[:4000]
    await db.commit()
    await db.refresh(row)
    return row


async def deprecate_experience(
    db,
    *,
    experience_id: str,
    reason: str,
    reviewer_id: str | None = None,
) -> TeachingExperience:
    row = await db.get(TeachingExperience, experience_id)
    if row is None:
        raise ExperienceStateError("经验不存在")
    if row.status == "deprecated":
        return row
    if not str(reason or "").strip():
        raise ValueError("废弃经验必须说明原因")
    row.status = "deprecated"
    row.deprecated_reason = str(reason).strip()[:1000]
    if reviewer_id:
        row.reviewed_by = reviewer_id
        row.reviewed_at = _now()
    await db.commit()
    await db.refresh(row)
    return row


async def supersede_experience(
    db,
    *,
    old_experience_id: str,
    new_experience_id: str,
    reviewer_id: str,
) -> tuple[TeachingExperience, TeachingExperience]:
    """新版本生效后废弃旧版本，并记录可追溯的版本关系。"""
    old = await db.get(TeachingExperience, old_experience_id)
    new = await db.get(TeachingExperience, new_experience_id)
    if old is None or new is None:
        raise ExperienceStateError("经验版本不存在")
    if new.status != "active":
        raise ExperienceStateError("只有 active 新经验可以替代旧经验")
    if old.school_id != new.school_id:
        raise ExperienceStateError("不能跨学校替代经验")
    new.supersedes_id = old.id
    if old.status != "deprecated":
        old.status = "deprecated"
        old.deprecated_reason = f"superseded_by:{new.id}"
        old.reviewed_by = reviewer_id
        old.reviewed_at = _now()
    await db.commit()
    await db.refresh(old)
    await db.refresh(new)
    return old, new


async def expire_overdue(db, *, school_id: str | None = None) -> int:
    """把已过期 active 经验标记为 deprecated；返回受影响行数。"""
    conditions = [
        TeachingExperience.status == "active",
        TeachingExperience.expires_at.is_not(None),
        TeachingExperience.expires_at <= _now(),
    ]
    if school_id:
        conditions.append(TeachingExperience.school_id == school_id)
    result = await db.execute(
        update(TeachingExperience)
        .where(*conditions)
        .values(status="deprecated", deprecated_reason="expired")
    )
    await db.commit()
    return int(result.rowcount or 0)


async def retrieve_for_context(
    db,
    *,
    school_id: str,
    course_id: str | None = None,
    point_ids: list[str] | None = None,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """只返回 active、未过期且课程隔离的经验。"""
    now = _now()
    conditions = [
        TeachingExperience.school_id == school_id,
        TeachingExperience.status.in_(RETRIEVABLE_STATUSES),
        or_(
            TeachingExperience.expires_at.is_(None),
            TeachingExperience.expires_at > now,
        ),
    ]
    if course_id and point_ids:
        conditions.append(
            or_(
                TeachingExperience.course_id == course_id,
                TeachingExperience.course_id.is_(None),
            )
        )
    elif course_id:
        conditions.append(
            or_(
                TeachingExperience.course_id == course_id,
                TeachingExperience.course_id.is_(None),
            )
        )
    elif point_ids:
        conditions.append(TeachingExperience.knowledge_point_id.in_(point_ids))
    rows = list(
        (
            await db.execute(
                select(TeachingExperience)
                .where(*conditions)
                .order_by(
                    TeachingExperience.validation_count.desc(),
                    TeachingExperience.confidence.desc(),
                    TeachingExperience.updated_at.desc(),
                )
                .limit(max(1, min(limit, 10)))
            )
        )
        .scalars()
        .all()
    )
    return [serialize_experience(row) for row in rows]
