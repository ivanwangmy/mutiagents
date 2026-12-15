"""学生知识掌握证据：从学情事实确定性派生，保留来源与置信度。

边界：

- 只读取 ``learning_events`` 与 ``assessment_results``，不做模型推断；
- 提问/反馈只能证明「接触过」，不能证明「掌握」或「未掌握」；
- 证据写入 ``knowledge_evidence``，以 (source_table, source_id, point) 幂等；
- 判定使用枚举 verdict，禁止二元「会/不会」。
"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Assessment,
    AssessmentResult,
    Course,
    CourseMember,
    KnowledgeEvidence,
    KnowledgePoint,
    LearningEvent,
    User,
)
from app.security.roles import PLATFORM_ADMIN, TEACHER
from app.security.timeutil import as_utc, utcnow

EVIDENCE_WINDOW_DAYS = 180
MASTERY_RATIO = 0.6

CONFIDENCE_RULES = {
    "quiz_correct": 0.9,
    "quiz_incorrect": 0.85,
    "repeated_incorrect": 0.95,
    "question_contact": 0.2,
    "self_report": 0.4,
    "feedback": 0.3,
}

VERDICT_LABELS = {
    "no_evidence": "没有掌握证据",
    "contacted_only": "仅接触过（提问/反馈），不能判断掌握",
    "mastery_evidence": "存在已验证的掌握证据",
    "struggling": "存在重复错误或最近错误证据",
    "insufficient_evidence": "证据不足（跨课程或时间过久）",
}


class EvidenceAccessError(PermissionError):
    pass


def _ratio(score: float | None, max_score: float | None) -> float | None:
    if score is None or not max_score:
        return None
    return round(float(score) / float(max_score), 3)


def _preview(text: str | None, limit: int = 120) -> str | None:
    if not text:
        return None
    return " ".join(str(text).split())[:limit]


async def _course_points(
    db: AsyncSession, course: Course
) -> tuple[list[KnowledgePoint], dict[str, KnowledgePoint]]:
    conditions = [KnowledgePoint.course_id == course.id]
    if course.curriculum_course_id:
        conditions.append(
            KnowledgePoint.curriculum_course_id == course.curriculum_course_id
        )
    points = list(
        (
            await db.execute(
                select(KnowledgePoint).where(
                    or_(*conditions), KnowledgePoint.status == "approved"
                )
            )
        )
        .scalars()
        .all()
    )
    by_name = {point.name: point for point in points if point.name}
    by_id = {point.id: point for point in points}
    return points, by_name | by_id


def _upsert(
    db: AsyncSession,
    cache: dict[tuple[str, str, str], KnowledgeEvidence],
    *,
    row: KnowledgeEvidence,
) -> KnowledgeEvidence:
    key = (row.source_table, row.source_id, row.knowledge_point_id or "")
    existing = cache.get(key)
    if existing is None:
        cache[key] = row
        db.add(row)
        return row
    existing.evidence_type = row.evidence_type
    existing.correct = row.correct
    existing.score_ratio = row.score_ratio
    existing.confidence = row.confidence
    existing.occurred_at = row.occurred_at
    existing.detail = row.detail
    if row.source_message_id is not None:
        existing.source_message_id = row.source_message_id
    return existing


async def refresh_evidence(
    db: AsyncSession, *, student_id: str, course_id: str
) -> int:
    """把课程内可解释的学情事实同步为知识证据；返回新增/更新条数。"""
    course = await db.get(Course, course_id)
    if course is None:
        return 0
    _, points = await _course_points(db, course)
    if not points:
        return 0

    existing_rows = list(
        (
            await db.execute(
                select(KnowledgeEvidence).where(
                    KnowledgeEvidence.student_id == student_id,
                    KnowledgeEvidence.course_id == course_id,
                )
            )
        )
        .scalars()
        .all()
    )
    cache = {
        (row.source_table, row.source_id, row.knowledge_point_id or ""): row
        for row in existing_rows
    }

    question_events = list(
        (
            await db.execute(
                select(LearningEvent).where(
                    LearningEvent.student_id == student_id,
                    LearningEvent.course_id == course_id,
                    LearningEvent.event_type == "question",
                    LearningEvent.knowledge_point_id.is_not(None),
                )
            )
        )
        .scalars()
        .all()
    )
    for event in question_events:
        if event.knowledge_point_id not in points:
            continue
        _upsert(
            db,
            cache,
            row=KnowledgeEvidence(
                school_id=event.school_id,
                student_id=student_id,
                course_id=course_id,
                knowledge_point_id=event.knowledge_point_id,
                evidence_type="question",
                correct=None,
                score_ratio=None,
                confidence=CONFIDENCE_RULES["question_contact"],
                source_table="learning_events",
                source_id=str(event.id),
                # P0 隐私修复：把来源消息带上，教师端才能按 visibility 排除私聊来源。
                source_message_id=event.message_id,
                occurred_at=as_utc(event.occurred_at) or utcnow(),
                detail={
                    "question_preview": (event.evidence or {}).get("question_preview"),
                    "knowledge_point_match": (event.evidence or {}).get(
                        "knowledge_point_match"
                    ),
                },
            ),
        )

    result_rows = list(
        (
            await db.execute(
                select(AssessmentResult, Assessment)
                .join(Assessment, AssessmentResult.assessment_id == Assessment.id)
                .where(
                    AssessmentResult.student_id == student_id,
                    Assessment.course_id == course_id,
                )
                .order_by(AssessmentResult.submitted_at.asc(), AssessmentResult.created_at.asc())
            )
        ).all()
    )
    last_correct: dict[str, bool | None] = {}
    for result, assessment in result_rows:
        detail = result.detail or {}
        for item in detail.get("knowledge_points") or []:
            if not isinstance(item, dict):
                continue
            point_id = item.get("point_id") or item.get("knowledge_point_id")
            point = points.get(point_id) if point_id else None
            if point is None and item.get("name"):
                point = points.get(str(item["name"]))
            if point is None:
                continue
            ratio = _ratio(item.get("score"), item.get("max_score"))
            if ratio is None:
                ratio = _ratio(result.score, result.max_score)
            correct = None if ratio is None else ratio >= MASTERY_RATIO
            previous = last_correct.get(point.id)
            if correct is False and previous is False:
                confidence = CONFIDENCE_RULES["repeated_incorrect"]
            elif correct is True:
                confidence = CONFIDENCE_RULES["quiz_correct"]
            elif correct is False:
                confidence = CONFIDENCE_RULES["quiz_incorrect"]
            else:
                confidence = CONFIDENCE_RULES["quiz_incorrect"]
            last_correct[point.id] = correct
            _upsert(
                db,
                cache,
                row=KnowledgeEvidence(
                    school_id=course.school_id,
                    student_id=student_id,
                    course_id=course_id,
                    knowledge_point_id=point.id,
                    evidence_type="quiz" if assessment.type == "quiz" else "homework",
                    correct=correct,
                    score_ratio=ratio,
                    confidence=confidence,
                    source_table="assessment_results",
                    source_id=str(result.id),
                    occurred_at=(
                        as_utc(result.submitted_at)
                        or as_utc(result.created_at)
                        or utcnow()
                    ),
                    detail={
                        "assessment_title": assessment.title,
                        "assessment_type": assessment.type,
                        "score": result.score,
                        "max_score": result.max_score,
                        "error_preview": _preview(
                            "；".join(str(x) for x in (detail.get("errors") or [])[:3])
                        ),
                    },
                ),
            )

    await db.commit()
    return len(cache)


def _verdict(items: list[KnowledgeEvidence], *, now=None) -> tuple[str, float]:
    if not items:
        return "no_evidence", 0.0
    now = now or utcnow()
    ordered = sorted(items, key=lambda row: as_utc(row.occurred_at) or now)
    last = ordered[-1]
    last_at = as_utc(last.occurred_at) or now
    if now - last_at > timedelta(days=EVIDENCE_WINDOW_DAYS):
        return "insufficient_evidence", round(max(row.confidence for row in ordered), 3)
    objective = [row for row in ordered if row.evidence_type in {"quiz", "homework"}]
    if not objective:
        return "contacted_only", round(max(row.confidence for row in ordered), 3)
    incorrect = sum(1 for row in objective if row.correct is False)
    correct = sum(1 for row in objective if row.correct is True)
    last_objective = objective[-1]
    if incorrect >= 2 or (incorrect >= 1 and last_objective.correct is False):
        return "struggling", round(max(row.confidence for row in objective), 3)
    if correct >= 1:
        return "mastery_evidence", round(max(row.confidence for row in objective), 3)
    return "insufficient_evidence", round(max(row.confidence for row in objective), 3)


def summarize_evidence(
    rows: list[KnowledgeEvidence], *, point_names: dict[str, str] | None = None
) -> dict[str, Any]:
    point_names = point_names or {}
    grouped: dict[str, list[KnowledgeEvidence]] = defaultdict(list)
    for row in rows:
        if row.knowledge_point_id:
            grouped[row.knowledge_point_id].append(row)
    items = []
    for point_id, values in grouped.items():
        verdict, confidence = _verdict(values)
        ordered = sorted(
            values, key=lambda row: as_utc(row.occurred_at) or utcnow()
        )
        items.append(
            {
                "knowledge_point_id": point_id,
                "knowledge_point_name": point_names.get(point_id),
                "verdict": verdict,
                "verdict_label": VERDICT_LABELS[verdict],
                "confidence": confidence,
                "evidence_count": len(values),
                "question_count": sum(
                    1 for row in values if row.evidence_type == "question"
                ),
                "correct_count": sum(1 for row in values if row.correct is True),
                "incorrect_count": sum(1 for row in values if row.correct is False),
                "last_evidence_at": (
                    (as_utc(ordered[-1].occurred_at) or utcnow()).isoformat()
                    if ordered
                    else None
                ),
            }
        )
    items.sort(key=lambda item: item["confidence"], reverse=True)
    overall = "no_evidence"
    if items:
        priority = {
            "struggling": 5,
            "mastery_evidence": 4,
            "insufficient_evidence": 3,
            "contacted_only": 2,
            "no_evidence": 1,
        }
        overall = max(items, key=lambda item: priority[item["verdict"]])["verdict"]
    return {
        "points": items,
        "overall_verdict": overall,
        "overall_label": VERDICT_LABELS[overall],
        "limitations": [
            "提问只表示接触过知识点，不能据此判断掌握或未掌握。",
            "掌握结论只来自教师录入的测验/作业按知识点拆分得分。",
            "超过 180 天或跨课程的证据标记为证据不足。",
        ],
    }


async def collect_evidence(
    db: AsyncSession,
    *,
    student_id: str,
    course_id: str,
    point_ids: list[str] | None = None,
    days: int = EVIDENCE_WINDOW_DAYS,
    refresh: bool = True,
) -> dict[str, Any]:
    if refresh:
        await refresh_evidence(db, student_id=student_id, course_id=course_id)
    conditions = [
        KnowledgeEvidence.student_id == student_id,
        KnowledgeEvidence.course_id == course_id,
    ]
    if point_ids:
        conditions.append(KnowledgeEvidence.knowledge_point_id.in_(point_ids))
    rows = list(
        (
            await db.execute(
                select(KnowledgeEvidence)
                .where(*conditions)
                .order_by(KnowledgeEvidence.occurred_at.desc())
                .limit(300)
            )
        )
        .scalars()
        .all()
    )
    names: dict[str, str] = {}
    ids = {row.knowledge_point_id for row in rows if row.knowledge_point_id}
    if ids:
        name_rows = await db.execute(
            select(KnowledgePoint.id, KnowledgePoint.name).where(
                KnowledgePoint.id.in_(ids)
            )
        )
        names = dict(name_rows.all())
    summary = summarize_evidence(rows, point_names=names)
    return {
        "student_id": student_id,
        "course_id": course_id,
        "window_days": days,
        "evidence": [
            {
                "id": row.id,
                "knowledge_point_id": row.knowledge_point_id,
                "knowledge_point_name": names.get(row.knowledge_point_id or ""),
                "evidence_type": row.evidence_type,
                "correct": row.correct,
                "score_ratio": row.score_ratio,
                "confidence": row.confidence,
                "source_table": row.source_table,
                "source_id": row.source_id,
                "occurred_at": (as_utc(row.occurred_at) or utcnow()).isoformat(),
                "detail": row.detail or {},
            }
            for row in rows[:50]
        ],
        "summary": summary,
        "messages": {
            "no_evidence": "暂无该知识点的掌握证据，不能推断学生已掌握或未掌握。",
            "contacted_only": "学生接触过该知识点，但没有客观测评证据。",
            "struggling": "存在重复错误或最近一次错误，建议针对性复习。",
            "mastery_evidence": "存在客观测评中的正确证据，可据此提供进阶内容。",
            "insufficient_evidence": "现有证据不足，需补充练习或测评。",
        },
    }


async def access_allowed(
    db: AsyncSession,
    *,
    actor: User,
    student_id: str,
    course_id: str,
) -> bool:
    course = await db.get(Course, course_id)
    if course is None or course.deleted_at is not None:
        return False
    if course.school_id != actor.school_id:
        return False
    if actor.id == student_id:
        return True
    if actor.role == PLATFORM_ADMIN:
        return True
    if actor.role == TEACHER:
        if course.teacher_id != actor.id:
            return False
        member = (
            await db.execute(
                select(CourseMember.id).where(
                    CourseMember.course_id == course_id,
                    CourseMember.user_id == student_id,
                    CourseMember.left_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        return member is not None
    return False


async def require_access(
    db: AsyncSession,
    *,
    actor: User,
    student_id: str,
    course_id: str,
) -> None:
    if not await access_allowed(
        db, actor=actor, student_id=student_id, course_id=course_id
    ):
        raise EvidenceAccessError("无权读取该学生的课程学情证据")


async def student_evidence_payload(
    db: AsyncSession,
    *,
    actor: User,
    student_id: str,
    course_id: str,
    point_ids: list[str] | None = None,
    days: int = EVIDENCE_WINDOW_DAYS,
) -> dict[str, Any]:
    await require_access(
        db, actor=actor, student_id=student_id, course_id=course_id
    )
    payload = await collect_evidence(
        db,
        student_id=student_id,
        course_id=course_id,
        point_ids=point_ids,
        days=days,
    )
    payload["scope"] = "self" if actor.id == student_id else "class"
    return payload
