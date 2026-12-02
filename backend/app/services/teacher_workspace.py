"""教师工作空间聚合查询（第 10 轮）。

所有数字都来自数据库真实记录：
- 课程 / 最近课堂 / 最近课件直接读取对应业务表；
- 待办由「进行中的课堂、已发布但成绩未录齐的测评、缺课件或缺学生的课程」确定性生成；
- 学情摘要复用第 7 轮的原始事件与测评结果口径（事件计数、活跃学生、得分率），
  **不计算掌握度、不做模型推断**；无数据时明确标记 data_insufficient。
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Assessment,
    AssessmentResult,
    ClassroomParticipant,
    ClassroomSession,
    Conversation,
    Course,
    CourseMember,
    LearningEvent,
    Presentation,
    User,
)
from app.security.timeutil import as_utc, utcnow
from app.services.learning_service import METRIC_LABELS

TODO_LIMIT = 12
RECENT_LIMIT = 5


def _iso(value) -> str | None:
    if value is None:
        return None
    moment = as_utc(value)
    return moment.isoformat() if moment else None


async def _owned_courses(db: AsyncSession, teacher_id: str) -> list[Course]:
    rows = await db.execute(
        select(Course)
        .where(Course.teacher_id == teacher_id, Course.deleted_at.is_(None))
        .order_by(Course.created_at.desc())
    )
    return list(rows.scalars().all())


async def _member_counts(db: AsyncSession, course_ids: list[str]) -> dict[str, int]:
    if not course_ids:
        return {}
    rows = await db.execute(
        select(CourseMember.course_id, func.count())
        .where(
            CourseMember.course_id.in_(course_ids),
            CourseMember.left_at.is_(None),
        )
        .group_by(CourseMember.course_id)
    )
    return {course_id: int(count) for course_id, count in rows.all()}


async def _presentation_counts(db: AsyncSession, course_ids: list[str]) -> dict[str, int]:
    if not course_ids:
        return {}
    rows = await db.execute(
        select(Presentation.course_id, func.count())
        .where(
            Presentation.course_id.in_(course_ids),
            Presentation.deleted_at.is_(None),
        )
        .group_by(Presentation.course_id)
    )
    return {course_id: int(count) for course_id, count in rows.all()}


async def _design_counts(
    db: AsyncSession, course_ids: list[str], teacher_id: str
) -> dict[str, int]:
    if not course_ids:
        return {}
    rows = await db.execute(
        select(Conversation.course_id, func.count())
        .where(
            Conversation.course_id.in_(course_ids),
            Conversation.purpose == "design",
            Conversation.created_by == teacher_id,
        )
        .group_by(Conversation.course_id)
    )
    return {course_id: int(count) for course_id, count in rows.all()}


async def _course_learning_rows(
    db: AsyncSession, course_ids: list[str], start, end
) -> tuple[dict[str, dict], dict[str, dict], set[str]]:
    event_stats: dict[str, dict] = {}
    result_stats: dict[str, dict] = {}
    active_students: set[str] = set()
    if not course_ids:
        return event_stats, result_stats, active_students

    rows = await db.execute(
        select(
            LearningEvent.course_id,
            func.count(LearningEvent.id),
            func.count(distinct(LearningEvent.student_id)),
        )
        .where(
            LearningEvent.course_id.in_(course_ids),
            LearningEvent.occurred_at >= start,
            LearningEvent.occurred_at <= end,
        )
        .group_by(LearningEvent.course_id)
    )
    for course_id, total, students in rows.all():
        event_stats[course_id] = {"total": int(total), "students": int(students)}

    student_rows = await db.execute(
        select(LearningEvent.student_id)
        .where(
            LearningEvent.course_id.in_(course_ids),
            LearningEvent.occurred_at >= start,
            LearningEvent.occurred_at <= end,
        )
        .distinct()
    )
    active_students = {row[0] for row in student_rows.all()}

    result_rows = await db.execute(
        select(
            Assessment.course_id,
            AssessmentResult.score,
            AssessmentResult.max_score,
        )
        .join(Assessment, Assessment.id == AssessmentResult.assessment_id)
        .where(
            Assessment.course_id.in_(course_ids),
            func.coalesce(
                AssessmentResult.submitted_at, AssessmentResult.created_at
            )
            >= start,
        )
    )
    for course_id, score, max_score in result_rows.all():
        bucket = result_stats.setdefault(course_id, {"count": 0, "ratios": []})
        if not max_score or max_score <= 0:
            continue
        bucket["count"] += 1
        bucket["ratios"].append(float(score) / float(max_score))

    return event_stats, result_stats, active_students


async def build_course_learning_summary(
    db: AsyncSession, course: Course, teacher_id: str, days: int = 30
) -> dict:
    """单课程学情摘要，供设计上下文与首页共用。"""
    end = utcnow()
    start = end - timedelta(days=max(1, days))
    members = await _member_counts(db, [course.id])
    events, results, active = await _course_learning_rows(db, [course.id], start, end)

    assessments_rows = list(
        (
            await db.execute(
                select(Assessment).where(Assessment.course_id == course.id)
            )
        )
        .scalars()
        .all()
    )
    submitted_rows = await db.execute(
        select(Assessment.id, func.count(AssessmentResult.id))
        .outerjoin(
            AssessmentResult,
            AssessmentResult.assessment_id == Assessment.id,
        )
        .where(Assessment.course_id == course.id)
        .group_by(Assessment.id)
    )
    submitted = {assessment_id: int(count) for assessment_id, count in submitted_rows.all()}

    event_stat = events.get(course.id, {"total": 0, "students": 0})
    result_stat = results.get(course.id, {"count": 0, "ratios": []})
    ratios = result_stat["ratios"]
    return {
        "course_id": course.id,
        "course_name": course.name,
        "member_count": members.get(course.id, 0),
        "active_student_count": event_stat["students"],
        "total_events": event_stat["total"],
        "assessment_count": len(assessments_rows),
        "published_assessment_count": sum(
            1 for row in assessments_rows if row.status == "published"
        ),
        "submitted_count": sum(submitted.values()),
        "avg_assessment_ratio": (
            round(sum(ratios) / len(ratios), 3) if ratios else None
        ),
        "data_insufficient": event_stat["total"] == 0 and not ratios,
    }


async def build_teacher_workspace(
    db: AsyncSession, teacher: User, days: int = 30
) -> dict:
    courses = await _owned_courses(db, teacher.id)
    course_ids = [course.id for course in courses]
    course_names = {course.id: course.name for course in courses}
    member_counts = await _member_counts(db, course_ids)
    presentation_counts = await _presentation_counts(db, course_ids)
    design_counts = await _design_counts(db, course_ids, teacher.id)

    last_session_rows = (
        await db.execute(
            select(
                ClassroomSession.course_id,
                func.max(
                    func.coalesce(
                        ClassroomSession.started_at, ClassroomSession.created_at
                    )
                ),
            )
            .where(ClassroomSession.course_id.in_(course_ids))
            .group_by(ClassroomSession.course_id)
        )
    ).all() if course_ids else []
    last_session_at = {
        course_id: _iso(moment) for course_id, moment in last_session_rows
    }

    session_rows = list(
        (
            await db.execute(
                select(ClassroomSession, Presentation.title)
                .join(Presentation, Presentation.id == ClassroomSession.presentation_id)
                .where(ClassroomSession.course_id.in_(course_ids))
                .order_by(
                    func.coalesce(
                        ClassroomSession.started_at, ClassroomSession.created_at
                    ).desc()
                )
                .limit(RECENT_LIMIT)
            )
        ).all()
    ) if course_ids else []
    session_ids = [session.id for session, _title in session_rows]
    participant_counts = dict(
        (
            await db.execute(
                select(
                    ClassroomParticipant.classroom_session_id, func.count()
                )
                .where(
                    ClassroomParticipant.classroom_session_id.in_(session_ids),
                    ClassroomParticipant.left_at.is_(None),
                )
                .group_by(ClassroomParticipant.classroom_session_id)
            )
        ).all()
    ) if session_ids else {}

    presentations = list(
        (
            await db.execute(
                select(Presentation)
                .where(
                    Presentation.course_id.in_(course_ids),
                    Presentation.deleted_at.is_(None),
                )
                .order_by(Presentation.created_at.desc())
                .limit(RECENT_LIMIT)
            )
        )
        .scalars()
        .all()
    ) if course_ids else []

    # 待办：全部由真实状态推导
    todos: list[dict] = []
    active_sessions = list(
        (
            await db.execute(
                select(ClassroomSession)
                .where(
                    ClassroomSession.course_id.in_(course_ids),
                    ClassroomSession.status == "active",
                )
                .order_by(ClassroomSession.started_at.desc())
                .limit(5)
            )
        )
        .scalars()
        .all()
    ) if course_ids else []
    for session in active_sessions:
        todos.append(
            {
                "id": f"session:{session.id}",
                "kind": "active_session",
                "label": "课堂进行中",
                "detail": f"{course_names.get(session.course_id, '课程')} · {session.title}",
                "course_id": session.course_id,
                "course_name": course_names.get(session.course_id),
                "href": f"/courses/{session.course_id}/sessions/{session.id}",
            }
        )

    assessment_rows = list(
        (
            await db.execute(
                select(Assessment, func.count(AssessmentResult.id))
                .outerjoin(
                    AssessmentResult,
                    AssessmentResult.assessment_id == Assessment.id,
                )
                .where(
                    Assessment.course_id.in_(course_ids),
                    Assessment.status == "published",
                )
                .group_by(Assessment.id)
                .order_by(Assessment.created_at.desc())
                .limit(5)
            )
        ).all()
    ) if course_ids else []
    for assessment, submitted in assessment_rows:
        members = member_counts.get(assessment.course_id, 0)
        if members == 0 or int(submitted) >= members:
            continue
        todos.append(
            {
                "id": f"assessment:{assessment.id}",
                "kind": "assessment_pending",
                "label": "成绩待录入",
                "detail": (
                    f"{course_names.get(assessment.course_id, '课程')} · "
                    f"{assessment.title}（已录 {int(submitted)}/{members}）"
                ),
                "course_id": assessment.course_id,
                "course_name": course_names.get(assessment.course_id),
                "href": f"/courses/{assessment.course_id}/insights",
            }
        )

    for course in courses:
        if presentation_counts.get(course.id, 0) == 0:
            todos.append(
                {
                    "id": f"ppt:{course.id}",
                    "kind": "missing_presentation",
                    "label": "尚未上传课件",
                    "detail": f"{course.name} · 上传 PPT 后才能组织实时课堂",
                    "course_id": course.id,
                    "course_name": course.name,
                    "href": f"/courses/{course.id}",
                }
            )
        if member_counts.get(course.id, 0) == 0:
            todos.append(
                {
                    "id": f"member:{course.id}",
                    "kind": "no_members",
                    "label": "还没有学生加入",
                    "detail": f"{course.name} · 生成邀请码并分享给学生",
                    "course_id": course.id,
                    "course_name": course.name,
                    "href": f"/courses/{course.id}",
                }
            )
    todos = todos[:TODO_LIMIT]

    end = utcnow()
    start = end - timedelta(days=max(1, days))
    event_stats, result_stats, active_students = await _course_learning_rows(
        db, course_ids, start, end
    )
    course_summaries = []
    for course in courses:
        event_stat = event_stats.get(course.id, {"total": 0, "students": 0})
        result_stat = result_stats.get(course.id, {"count": 0, "ratios": []})
        ratios = result_stat["ratios"]
        course_summaries.append(
            {
                "course_id": course.id,
                "course_name": course.name,
                "member_count": member_counts.get(course.id, 0),
                "active_student_count": event_stat["students"],
                "total_events": event_stat["total"],
                "submitted_count": len(ratios),
                "avg_assessment_ratio": (
                    round(sum(ratios) / len(ratios), 3) if ratios else None
                ),
                "data_insufficient": event_stat["total"] == 0 and not ratios,
            }
        )

    total_events = sum(item["total_events"] for item in course_summaries)
    total_submitted = sum(item["submitted_count"] for item in course_summaries)

    return {
        "teacher": {"id": teacher.id, "name": teacher.name},
        "days": max(1, days),
        "generated_at": end.isoformat(),
        "courses": [
            {
                "id": course.id,
                "name": course.name,
                "term": course.term,
                "class_name": course.class_name,
                "status": course.status,
                "description": course.description,
                "member_count": member_counts.get(course.id, 0),
                "presentation_count": presentation_counts.get(course.id, 0),
                "design_discussion_count": design_counts.get(course.id, 0),
                "last_session_at": last_session_at.get(course.id),
            }
            for course in courses
        ],
        "recent_sessions": [
            {
                "id": session.id,
                "course_id": session.course_id,
                "course_name": course_names.get(session.course_id),
                "title": session.title,
                "presentation_title": presentation_title,
                "status": session.status,
                "current_slide_index": int(session.current_slide_index),
                "participant_count": int(
                    participant_counts.get(session.id, 0)
                ),
                "started_at": _iso(session.started_at),
                "ended_at": _iso(session.ended_at),
            }
            for session, presentation_title in session_rows
        ],
        "recent_presentations": [
            {
                "id": presentation.id,
                "course_id": presentation.course_id,
                "course_name": course_names.get(presentation.course_id),
                "title": presentation.title,
                "slide_count": int(presentation.slide_count or 0),
                "status": presentation.status,
                "render_status": presentation.render_status,
                "created_at": _iso(presentation.created_at),
            }
            for presentation in presentations
        ],
        "todos": todos,
        "learning": {
            "window": {"start": start.isoformat(), "end": end.isoformat()},
            "course_summaries": course_summaries,
            "totals": {
                "total_events": total_events,
                "active_student_count": len(active_students),
                "submitted_count": total_submitted,
            },
            "data_insufficient": total_events == 0 and total_submitted == 0,
            "metric_labels": METRIC_LABELS,
            "note": (
                "摘要只统计学习事件与教师录入的测评结果；"
                "提问次数不代表掌握程度，模型推断本轮未使用。"
            ),
        },
    }
