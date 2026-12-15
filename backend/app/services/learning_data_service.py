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

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Course,
    CourseMember,
    EvidenceConceptLink,
    KnowledgeEvidence,
    KnowledgePoint,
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
    """教师可见的证据 ID（fail-closed）：
    - 无来源消息（测评/自述等结构化证据）：允许；
    - 有来源消息但归属快照缺失/private/未知：一律排除；
    - 归属快照为 course/classroom：允许。
    """
    rows = (
        await db.execute(
            select(
                KnowledgeEvidence.id,
                KnowledgeEvidence.source_message_id,
                MessageLearningContext.conversation_visibility,
            )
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
    for eid, source_message_id, visibility in rows:
        if source_message_id is None:
            # 无来源消息（教师录入测评等结构化证据）：结构性允许。
            allowed.add(eid)
        elif visibility in TEACHER_VISIBLE:
            # 有明确课程/课堂归属快照：允许。
            allowed.add(eid)
        # 其余（private / NULL 快照 / 未知可见性）一律 fail-closed 排除，
        # 防止私聊或归属缺失的证据进入教师端课程学情。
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
# 快照生成（P1 修复：让结论/趋势链路有真实生产者，且可追溯、不编造）
# ---------------------------------------------------------------------------
SNAPSHOT_ANALYSIS_VERSION = "snapshot-v1"
SNAPSHOT_PROMPT_VERSION = "mia.md@2026-12-15"
SNAPSHOT_MODEL_VERSION = "deterministic-rules"


def _error_types_from_evidence(items: list[dict[str, Any]]) -> list[str]:
    types: list[str] = []
    for item in items:
        detail = item.get("detail") or {}
        preview = detail.get("error_preview") or detail.get("main_error_type")
        if isinstance(preview, str) and preview.strip() and preview not in types:
            types.append(preview.strip()[:60])
        if item.get("correct") is False and "错误作答" not in types:
            types.append("错误作答")
    return types[:10]


async def _course_point_total(db: AsyncSession, course_id: str) -> int:
    return int(
        (
            await db.execute(
                select(func.count(KnowledgePoint.id)).where(
                    KnowledgePoint.course_id == course_id,
                    KnowledgePoint.status == "approved",
                )
            )
        ).scalar()
        or 0
    )


async def refresh_student_snapshot(
    db: AsyncSession, *, student_id: str, course_id: str
) -> AnalyticsSnapshot | None:
    """基于真实证据生成/复用学生学情快照；无证据则不生成（保持 data_insufficient）。

    幂等：若现有最新快照的 evidence_ids 与当前证据完全一致，直接复用，不重复落库。
    结论文本是确定性事实陈述，不含模型推断，所有数字来自 collect_evidence。
    """
    payload = await evidence_svc.collect_evidence(
        db, student_id=student_id, course_id=course_id, refresh=False
    )
    items = payload.get("evidence") or []
    if not items:
        return None
    evidence_ids = [i["id"] for i in items if i.get("id")]
    concept_ids = [i["knowledge_point_id"] for i in items if i.get("knowledge_point_id")]

    latest = (
        await db.execute(
            select(AnalyticsSnapshot)
            .where(
                AnalyticsSnapshot.scope == "student",
                AnalyticsSnapshot.course_id == course_id,
                AnalyticsSnapshot.student_id == student_id,
            )
            .order_by(AnalyticsSnapshot.generated_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if latest is not None and list(latest.evidence_ids or []) == evidence_ids:
        return latest

    total_points = await _course_point_total(db, course_id)
    coverage = round(len(set(concept_ids)) / total_points, 4) if total_points else 0.0
    summary = payload.get("summary") or {}
    verdict = summary.get("overall_label") or summary.get("overall_verdict") or "证据不足"
    conclusion = (
        f"截至本次分析，该学生在本课程有 {len(evidence_ids)} 条有效学习证据，"
        f"覆盖 {len(set(concept_ids))} 个知识点；整体证据判定为“{verdict}”。"
        "本结论由后端确定性规则生成，可按 evidence_ids 逐条追溯。"
    )
    return await create_snapshot(
        db,
        scope="student",
        course_id=course_id,
        student_id=student_id,
        conclusion_text=conclusion,
        evidence_ids=evidence_ids,
        concept_ids=list(dict.fromkeys(concept_ids)),
        student_count=1,
        evidence_count=len(evidence_ids),
        coverage_rate=coverage,
        main_error_types=_error_types_from_evidence(items),
        source_classrooms=[],
        source_activities=sorted({i.get("evidence_type", "") for i in items if i.get("evidence_type")}),
        analysis_version=SNAPSHOT_ANALYSIS_VERSION,
        prompt_version=SNAPSHOT_PROMPT_VERSION,
        model_version=SNAPSHOT_MODEL_VERSION,
    )


async def refresh_course_snapshot(
    db: AsyncSession, *, course_id: str
) -> AnalyticsSnapshot | None:
    """汇总课程全体在课学生的真实证据生成课程快照；无证据则不生成。"""
    member_ids = (
        await db.execute(
            select(CourseMember.user_id).where(
                CourseMember.course_id == course_id,
                CourseMember.left_at.is_(None),
            )
        )
    ).scalars().all()
    all_evidence_ids: list[str] = []
    all_concept_ids: list[str] = []
    all_errors: list[str] = []
    all_activities: set[str] = set()
    for sid in member_ids:
        payload = await evidence_svc.collect_evidence(
            db, student_id=sid, course_id=course_id, refresh=False
        )
        for item in payload.get("evidence") or []:
            if item.get("id"):
                all_evidence_ids.append(item["id"])
            if item.get("knowledge_point_id"):
                all_concept_ids.append(item["knowledge_point_id"])
            if item.get("evidence_type"):
                all_activities.add(item["evidence_type"])
        for err in _error_types_from_evidence(payload.get("evidence") or []):
            if err not in all_errors:
                all_errors.append(err)
    if not all_evidence_ids:
        return None

    latest = (
        await db.execute(
            select(AnalyticsSnapshot)
            .where(
                AnalyticsSnapshot.scope == "course",
                AnalyticsSnapshot.course_id == course_id,
                AnalyticsSnapshot.student_id.is_(None),
            )
            .order_by(AnalyticsSnapshot.generated_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if latest is not None and set(latest.evidence_ids or []) == set(all_evidence_ids):
        return latest

    total_points = await _course_point_total(db, course_id)
    coverage = round(len(set(all_concept_ids)) / total_points, 4) if total_points else 0.0
    conclusion = (
        f"本课程在课 {len(member_ids)} 人，当前累计 {len(all_evidence_ids)} 条有效学习证据，"
        f"覆盖 {len(set(all_concept_ids))} 个知识点；常见错误线索："
        f"{('、'.join(all_errors[:3]) if all_errors else '暂无')}。"
        "本结论由后端确定性规则生成，可按 evidence_ids 逐条追溯。"
    )
    return await create_snapshot(
        db,
        scope="course",
        course_id=course_id,
        student_id=None,
        conclusion_text=conclusion,
        evidence_ids=all_evidence_ids,
        concept_ids=list(dict.fromkeys(all_concept_ids)),
        student_count=len(member_ids),
        evidence_count=len(all_evidence_ids),
        coverage_rate=coverage,
        main_error_types=all_errors,
        source_classrooms=[],
        source_activities=sorted(all_activities),
        analysis_version=SNAPSHOT_ANALYSIS_VERSION,
        prompt_version=SNAPSHOT_PROMPT_VERSION,
        model_version=SNAPSHOT_MODEL_VERSION,
    )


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

    # P1 修复：读取趋势时若已有真实证据但尚无快照，先生成一条（幂等）。
    if scope == "student":
        await refresh_student_snapshot(db, student_id=student_id, course_id=course_id)
    else:
        await refresh_course_snapshot(db, course_id=course_id)
    await db.flush()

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
