"""统一学习数据访问服务（第二轮）。

教师端与学生端共用本服务；所有读取必须先经权限校验。
前端不得直接查询数据库，Mia 不得绕过本服务访问原始表。

关键能力（任务书第二轮 §6）：
- 获取学生某课程/全部课程的学习证据（默认排除私人讨论来源）
- 获取学生知识点状态 / 课程知识点统计
- 获取学生/课程学习趋势（基于 analytics_snapshots 时序）
- 写入归属快照、证据关联与状态（幂等）

权限：复用 learning_evidence_service.access_allowed，
并额外按 conversation_visibility 过滤私人讨论。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Course,
    CourseMember,
    EvidenceConceptLink,
    KnowledgeEvidence,
    LearningRecommendation,
    MessageLearningContext,
    StudentConceptState,
    User,
    AnalyticsSnapshot,
)
from app.models.learning import LearningEvent
from app.security.roles import PLATFORM_ADMIN, TEACHER
from app.services import learning_evidence_service as evidence_svc

# 教师端课程整体分析只纳入这两种可见性；private 一律排除。
TEACHER_VISIBLE = ("course", "classroom")
ALL_MASTERY_LEVELS = (
    "not_assessed",
    "emerging",
    "developing",
    "proficient",
    "needs_support",
)


class LearningDataAccessError(PermissionError):
    """无权读取目标学情数据。"""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# 权限
# ---------------------------------------------------------------------------
async def can_read_student(
    db: AsyncSession, *, actor: User, student_id: str, course_id: str
) -> bool:
    return await evidence_svc.access_allowed(
        db, actor=actor, student_id=student_id, course_id=course_id
    )


async def require_read_student(
    db: AsyncSession, *, actor: User, student_id: str, course_id: str
) -> None:
    if not await can_read_student(db, actor=actor, student_id=student_id, course_id=course_id):
        raise LearningDataAccessError("无权读取该学生的课程学情数据")


async def require_course_owner(
    db: AsyncSession, *, actor: User, course_id: str
) -> Course:
    """教师须为课程负责人；管理员放行（仅统计，不看个体私人内容）。"""
    course = await db.get(Course, course_id)
    if course is None or course.deleted_at is not None:
        raise LearningDataAccessError("课程不存在或已归档")
    if actor.role == PLATFORM_ADMIN:
        return course
    if actor.role != TEACHER or course.teacher_id != actor.id:
        raise LearningDataAccessError("仅课程负责人可读取课程整体学情")
    return course


async def require_course_member(
    db: AsyncSession, *, actor: User, course_id: str
) -> Course:
    """学生须为在课成员。"""
    course = await db.get(Course, course_id)
    if course is None or course.deleted_at is not None:
        raise LearningDataAccessError("课程不存在或已归档")
    if actor.role == PLATFORM_ADMIN:
        return course
    member = (
        await db.execute(
            select(CourseMember.id).where(
                CourseMember.course_id == course_id,
                CourseMember.user_id == actor.id,
                CourseMember.left_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if member is None:
        raise LearningDataAccessError("你不是该课程的在课成员")
    return course


# ---------------------------------------------------------------------------
# 归属快照写入（消息产生时调用，幂等）
# ---------------------------------------------------------------------------
async def snapshot_message_context(
    db: AsyncSession,
    *,
    message_id: str,
    sender_kind: str,
    student_id: str | None = None,
    course_id: str | None = None,
    classroom_session_id: str | None = None,
    slide_index: int | None = None,
    visibility: str | None = None,
    source_kind: str | None = None,
) -> MessageLearningContext:
    """写入/更新一条消息归属快照。以 message_id 唯一，重复调用不产生重复行。"""
    existing = (
        await db.execute(
            select(MessageLearningContext).where(
                MessageLearningContext.message_id == message_id
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    row = MessageLearningContext(
        message_id=message_id,
        sender_kind=sender_kind,
        student_id=student_id,
        course_id=course_id,
        classroom_session_id=classroom_session_id,
        slide_index=slide_index,
        conversation_visibility=visibility,
        source_kind=source_kind,
    )
    db.add(row)
    await db.flush()
    return row


# ---------------------------------------------------------------------------
# 证据读取（统一口径，默认排除私人讨论）
# ---------------------------------------------------------------------------
async def get_student_course_evidence(
    db: AsyncSession,
    *,
    actor: User,
    student_id: str,
    course_id: str,
    include_private: bool = False,
    days: int = evidence_svc.EVIDENCE_WINDOW_DAYS,
) -> dict[str, Any]:
    """学生某课程的有效学习证据。本人可看自己全部来源；教师端默认排除私聊。"""
    await require_read_student(db, actor=actor, student_id=student_id, course_id=course_id)
    payload = await evidence_svc.collect_evidence(
        db, student_id=student_id, course_id=course_id, days=days
    )

    # 若调用方是教师/管理员（非本人），按可见性过滤私聊来源的证据。
    if actor.id != student_id:
        allowed_ids = await _visible_evidence_ids(
            db, student_id=student_id, course_id=course_id
        )
        items = [e for e in payload.get("items", []) if e.get("id") in allowed_ids]
        payload["items"] = items
        payload["total"] = len(items)
    elif not include_private:
        # 学生本人查看时标记来源，由前端分区展示；不过滤（学生有权看自己的私聊证据）。
        pass
    return payload


async def _visible_evidence_ids(
    db: AsyncSession, *, student_id: str, course_id: str
) -> set[str]:
    """教师可见的证据 ID：来源消息归属可见性为 course/classroom，或无来源消息（测评等）。"""
    rows = (
        await db.execute(
            select(KnowledgeEvidence.id, MessageLearningContext.conversation_visibility)
            .outerjoin(
                MessageLearningContext,
                KnowledgeEvidence.source_message_id == MessageLearningContext.message_id,
            )
            .where(
                KnowledgeEvidence.student_id == student_id,
                KnowledgeEvidence.course_id == course_id,
            )
        )
    ).all()
    allowed = set()
    for eid, visibility in rows:
        if visibility is None or visibility in TEACHER_VISIBLE:
            allowed.add(eid)
    return allowed


async def get_student_all_courses_evidence(
    db: AsyncSession, *, actor: User, student_id: str
) -> dict[str, Any]:
    """学生跨课程证据汇总：只汇总该学生有权访问的课程。"""
    if actor.id != student_id and actor.role != PLATFORM_ADMIN:
        raise LearningDataAccessError("只能汇总本人的跨课程学情")
    memberships = (
        await db.execute(
            select(CourseMember.course_id).where(
                CourseMember.user_id == student_id,
                CourseMember.left_at.is_(None),
            )
        )
    ).scalars().all()
    per_course: dict[str, Any] = {}
    for cid in memberships:
        course = await db.get(Course, cid)
        if course is None or course.deleted_at is not None:
            continue
        per_course[cid] = await evidence_svc.collect_evidence(
            db, student_id=student_id, course_id=cid
        )
    return {"student_id": student_id, "courses": per_course, "course_count": len(per_course)}


async def get_course_all_students_evidence(
    db: AsyncSession, *, actor: User, course_id: str
) -> dict[str, Any]:
    """教师获取课程全部学生的有效学习数据（排除私聊来源）。"""
    await require_course_owner(db, actor=actor, course_id=course_id)
    members = (
        await db.execute(
            select(CourseMember.user_id).where(
                CourseMember.course_id == course_id,
                CourseMember.left_at.is_(None),
            )
        )
    ).scalars().all()
    per_student: dict[str, Any] = {}
    for sid in members:
        allowed_ids = await _visible_evidence_ids(db, student_id=sid, course_id=course_id)
        if not allowed_ids:
            continue
        payload = await evidence_svc.collect_evidence(db, student_id=sid, course_id=course_id)
        payload["items"] = [e for e in payload.get("items", []) if e.get("id") in allowed_ids]
        per_student[sid] = payload
    return {"course_id": course_id, "students": per_student, "student_count": len(per_student)}


# ---------------------------------------------------------------------------
# 状态与统计
# ---------------------------------------------------------------------------
async def get_student_concept_states(
    db: AsyncSession, *, actor: User, student_id: str, course_id: str
) -> list[StudentConceptState]:
    await require_read_student(db, actor=actor, student_id=student_id, course_id=course_id)
    return list(
        (
            await db.execute(
                select(StudentConceptState).where(
                    StudentConceptState.student_id == student_id,
                    StudentConceptState.course_id == course_id,
                )
            )
        ).scalars().all()
    )


async def get_course_concept_stats(
    db: AsyncSession, *, actor: User, course_id: str
) -> dict[str, Any]:
    """课程知识点统计：每状态人数、证据数、覆盖率。不含未评估学生。"""
    await require_course_owner(db, actor=actor, course_id=course_id)
    states = (
        await db.execute(
            select(StudentConceptState).where(StudentConceptState.course_id == course_id)
        )
    ).scalars().all()
    by_point: dict[str, dict[str, Any]] = {}
    for s in states:
        key = s.knowledge_point_id or "__unmatched__"
        slot = by_point.setdefault(
            key,
            {"levels": {lv: 0 for lv in ALL_MASTERY_LEVELS}, "evidence_count": 0, "students": set()},
        )
        if s.mastery_level in slot["levels"]:
            slot["levels"][s.mastery_level] += 1
        slot["evidence_count"] += s.evidence_count
        slot["students"].add(s.student_id)
    result = {}
    for key, slot in by_point.items():
        result[key] = {
            "levels": slot["levels"],
            "evidence_count": slot["evidence_count"],
            "student_count": len(slot["students"]),
        }
    return {"course_id": course_id, "concepts": result}


# ---------------------------------------------------------------------------
# 趋势（基于快照，无真实历史则 data_insufficient）
# ---------------------------------------------------------------------------
async def get_learning_trends(
    db: AsyncSession,
    *,
    actor: User,
    scope: str,
    course_id: str,
    student_id: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    if scope == "student":
        if student_id is None:
            raise LearningDataAccessError("学生趋势需要 student_id")
        await require_read_student(
            db, actor=actor, student_id=student_id, course_id=course_id
        )
    elif scope == "course":
        await require_course_owner(db, actor=actor, course_id=course_id)
    else:
        raise LearningDataAccessError("scope 必须为 student 或 course")

    stmt = select(AnalyticsSnapshot).where(AnalyticsSnapshot.course_id == course_id)
    if student_id is not None:
        stmt = stmt.where(AnalyticsSnapshot.student_id == student_id)
    else:
        stmt = stmt.where(AnalyticsSnapshot.student_id.is_(None))
    stmt = stmt.order_by(AnalyticsSnapshot.generated_at.desc()).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return {
        "scope": scope,
        "course_id": course_id,
        "data_insufficient": len(rows) == 0,
        "snapshots": [snapshot_payload(r) for r in rows],
    }


def snapshot_payload(row: AnalyticsSnapshot) -> dict[str, Any]:
    """快照 → 前端可追溯载荷（证据引用 + 覆盖率 + 生成时间 + 版本）。"""
    return {
        "id": row.id,
        "scope": row.scope,
        "course_id": row.course_id,
        "student_id": row.student_id,
        "conclusion": row.conclusion_text,
        "evidence_ids": row.evidence_ids,
        "concept_ids": row.concept_ids,
        "student_count": row.student_count,
        "evidence_count": row.evidence_count,
        "coverage_rate": row.coverage_rate,
        "main_error_types": row.main_error_types,
        "source_classrooms": row.source_classrooms,
        "source_activities": row.source_activities,
        "generated_at": row.generated_at.isoformat() if row.generated_at else None,
        "analysis_version": row.analysis_version,
        "prompt_version": row.prompt_version,
        "model_version": row.model_version,
        "data_insufficient": row.data_insufficient,
    }


# ---------------------------------------------------------------------------
# 落库（第三轮证据提取/状态更新调用）
# ---------------------------------------------------------------------------
async def upsert_concept_state(
    db: AsyncSession,
    *,
    student_id: str,
    course_id: str,
    knowledge_point_id: str | None,
    mastery_level: str,
    confidence: float,
    evidence_count: int,
    positive_count: int,
    negative_count: int,
    independent_count: int,
    state_reason: dict[str, Any],
    analysis_version: str,
) -> StudentConceptState:
    if mastery_level not in ALL_MASTERY_LEVELS:
        raise ValueError(f"非法 mastery_level: {mastery_level}")
    existing = (
        await db.execute(
            select(StudentConceptState).where(
                StudentConceptState.student_id == student_id,
                StudentConceptState.course_id == course_id,
                StudentConceptState.knowledge_point_id.is_(knowledge_point_id)
                if knowledge_point_id is None
                else StudentConceptState.knowledge_point_id == knowledge_point_id,
            )
        )
    ).scalar_one_or_none()
    now = _utcnow()
    if existing is None:
        row = StudentConceptState(
            student_id=student_id,
            course_id=course_id,
            knowledge_point_id=knowledge_point_id,
            mastery_level=mastery_level,
        )
        db.add(row)
    else:
        row = existing  # 状态可更新；原始证据不可覆盖。
    row.mastery_level = mastery_level
    row.confidence = confidence
    row.evidence_count = evidence_count
    row.positive_count = positive_count
    row.negative_count = negative_count
    row.independent_count = independent_count
    row.state_reason = state_reason
    row.analysis_version = analysis_version
    row.last_analyzed_at = now
    await db.flush()
    return row


async def create_snapshot(
    db: AsyncSession,
    *,
    scope: str,
    course_id: str,
    student_id: str | None,
    conclusion_text: str | None,
    evidence_ids: list[str],
    concept_ids: list[str],
    student_count: int,
    evidence_count: int,
    coverage_rate: float,
    main_error_types: list[str],
    source_classrooms: list[str],
    source_activities: list[str],
    analysis_version: str,
    prompt_version: str | None = None,
    model_version: str | None = None,
    data_insufficient: bool = False,
) -> AnalyticsSnapshot:
    row = AnalyticsSnapshot(
        scope=scope,
        course_id=course_id,
        student_id=student_id,
        conclusion_text=conclusion_text,
        evidence_ids=evidence_ids,
        concept_ids=concept_ids,
        student_count=student_count,
        evidence_count=evidence_count,
        coverage_rate=coverage_rate,
        main_error_types=main_error_types,
        source_classrooms=source_classrooms,
        source_activities=source_activities,
        generated_at=_utcnow(),
        analysis_version=analysis_version,
        prompt_version=prompt_version,
        model_version=model_version,
        data_insufficient=data_insufficient,
    )
    db.add(row)
    await db.flush()
    return row


async def create_recommendation(
    db: AsyncSession,
    *,
    scope: str,
    course_id: str,
    student_id: str | None,
    content: str,
    evidence_ids: list[str],
    snapshot_id: str | None = None,
    analysis_version: str,
) -> LearningRecommendation:
    row = LearningRecommendation(
        scope=scope,
        course_id=course_id,
        student_id=student_id,
        content=content,
        evidence_ids=evidence_ids,
        snapshot_id=snapshot_id,
        analysis_version=analysis_version,
        generated_at=_utcnow(),
    )
    db.add(row)
    await db.flush()
    return row
