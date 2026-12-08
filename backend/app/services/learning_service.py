"""学习事件采集与确定性学情统计。

边界（第 7 轮）：

- 只做「事实统计」：事件计数、提问重复、测评得分率、常见错误；**不计算掌握度评分**。
- 对话困难（提问/反馈）、客观测评、学生自述三类信号始终分开返回，不合并成一个结论。
- 无数据时返回 `data_insufficient=true`，不生成任何替代性统计。
- 事件 evidence 只保存截断预览与结构化字段，不落对话全文。
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import (
    Assessment,
    AssessmentResult,
    Course,
    CourseMember,
    KnowledgePoint,
    LearningAccessLog,
    LearningEvent,
    Message,
    User,
)
from app.security.roles import STUDENT
from app.security.timeutil import as_utc, utcnow

# 预览长度：evidence 中绝不保存对话全文
PREVIEW_CHARS = 200
COMMENT_CHARS = 200

# 需复习/薄弱判定阈值：仅用于客观测评得分率（<60%）
REVIEW_RATIO_THRESHOLD = 0.6

EVENT_TYPE_LABELS = {
    "question": "提问",
    "feedback": "对话反馈",
    "self_report": "学习自述",
    "quiz_result": "测验结果",
    "homework_result": "作业结果",
    "member_joined": "加入课程",
}

METRIC_LABELS = {
    "objective_assessment": "客观测评数据：教师录入的测验/作业得分，直接来自 assessment_results",
    "dialogue_difficulty": "对话困难信号：来自提问与对话反馈，只反映交互行为，不代表掌握程度",
    "self_report": "学生自述：学生主动提交的主观学习反馈",
    "model_inference": "模型推断：本轮未使用，所有数字都由后端确定性计算",
}

_PUNCTUATION = re.compile(r"[\s，。！？、；：,.!?;:\"'“”‘’（）()\[\]【】<>《》]+")


def normalize_question(text: str) -> str:
    """归一化提问文本：去空白与常见标点后转小写，用于重复提问检测。"""
    return _PUNCTUATION.sub("", (text or "").strip().lower())


def question_hash(text: str) -> str:
    return hashlib.sha256(normalize_question(text).encode("utf-8")).hexdigest()


def _preview(text: str | None, limit: int = PREVIEW_CHARS) -> str | None:
    if not text:
        return None
    body = " ".join(text.split())
    return body[:limit]


def _ratio(score: float | None, max_score: float | None) -> float | None:
    if score is None or not max_score:
        return None
    return round(float(score) / float(max_score), 3)


def _event_summary(event: LearningEvent) -> str | None:
    evidence = event.evidence or {}
    if event.event_type == "question":
        return evidence.get("question_preview")
    if event.event_type == "feedback":
        rating = evidence.get("rating")
        label = {1: "有帮助", 0: "中立", -1: "没帮助"}.get(rating, "已反馈")
        comment = evidence.get("comment_preview")
        return f"对话反馈：{label}" + (f"（{comment}）" if comment else "")
    if event.event_type == "self_report":
        rating = evidence.get("rating")
        comment = evidence.get("comment_preview")
        return f"学习自述：{rating}/5" + (f"（{comment}）" if comment else "")
    if event.event_type in ("quiz_result", "homework_result"):
        score = evidence.get("score")
        max_score = evidence.get("max_score")
        title = evidence.get("assessment_title")
        return f"{title or '测评'}：{score}/{max_score}"
    if event.event_type == "member_joined":
        return "加入课程"
    return None


async def _course_names(session: AsyncSession, ids: set[str]) -> dict[str, str]:
    if not ids:
        return {}
    rows = await session.execute(select(Course.id, Course.name).where(Course.id.in_(ids)))
    return dict(rows.all())


async def _match_knowledge_point(
    session: AsyncSession, course_id: str, text: str
) -> tuple[str, str] | None:
    """按知识点名称做确定性包含匹配；命中多个时取名称最长者。

    仅用于给提问打上课程内知识点标签，属于可解释的字符串匹配，
    不作为掌握度判断依据。
    """
    body = (text or "").strip()
    if not body:
        return None
    course = await session.get(Course, course_id)
    conditions = [KnowledgePoint.course_id == course_id]
    # 培养方案导入的知识点可能尚未回填 course_id，这里同时按培养方案课程匹配，
    # 避免导入知识点无法给提问打标签。
    if course is not None and course.curriculum_course_id:
        conditions.append(
            KnowledgePoint.curriculum_course_id == course.curriculum_course_id
        )
    rows = (
        await session.execute(
            select(KnowledgePoint.id, KnowledgePoint.name)
            .where(
                or_(*conditions),
                KnowledgePoint.status == "approved",
            )
            .limit(500)
        )
    ).all()
    matches = [(kid, name) for kid, name in rows if name and len(name) >= 2 and name in body]
    if not matches:
        return None
    return max(matches, key=lambda item: len(item[1]))


# ---------------------------------------------------------------------------
# 事件采集
# ---------------------------------------------------------------------------


async def record_question_event(
    session: AsyncSession,
    *,
    conversation: Any,
    student: User,
    message: Message,
    content: str,
) -> LearningEvent | None:
    """记录学生课程提问。无课程关联或非学生时不记录。"""
    course_id = getattr(conversation, "course_id", None)
    if not course_id or student.role != STUDENT:
        return None
    course = await session.get(Course, course_id)
    if course is None or course.deleted_at is not None:
        return None
    matched = await _match_knowledge_point(session, course.id, content)
    evidence: dict[str, Any] = {
        "question_preview": _preview(content),
        "question_hash": question_hash(content),
        "question_chars": len(content or ""),
        "agent_ids": list(conversation.selected_agent_ids or []),
        "message_id": message.id,
    }
    if matched is not None:
        evidence["knowledge_point_name"] = matched[1]
        evidence["knowledge_point_match"] = "name_contains"
    event = LearningEvent(
        school_id=course.school_id,
        student_id=student.id,
        course_id=course.id,
        knowledge_point_id=matched[0] if matched else None,
        message_id=message.id,
        discussion_id=conversation.id,
        task_id=getattr(message, "task_id", None),
        event_type="question",
        source="user",
        occurred_at=as_utc(message.created_at) or utcnow(),
        evidence=evidence,
    )
    session.add(event)
    return event


async def record_feedback_event(
    session: AsyncSession,
    *,
    conversation: Any,
    student: User,
    feedback: Any,
) -> LearningEvent | None:
    """记录学生对某条回答的显式反馈（赞/踩/中性）。"""
    course_id = getattr(conversation, "course_id", None)
    if not course_id or student.role != STUDENT:
        return None
    course = await session.get(Course, course_id)
    if course is None or course.deleted_at is not None:
        return None
    event = LearningEvent(
        school_id=course.school_id,
        student_id=student.id,
        course_id=course.id,
        message_id=feedback.message_id,
        discussion_id=conversation.id,
        event_type="feedback",
        source="user",
        occurred_at=as_utc(feedback.created_at) or utcnow(),
        evidence={
            "rating": feedback.rating,
            "comment_preview": _preview(feedback.comment, COMMENT_CHARS),
            "agent_id": feedback.agent_id,
            "message_id": feedback.message_id,
        },
    )
    session.add(event)
    return event


async def record_self_report(
    session: AsyncSession,
    *,
    course: Course,
    student: User,
    rating: int,
    comment: str,
) -> LearningEvent:
    event = LearningEvent(
        school_id=course.school_id,
        student_id=student.id,
        course_id=course.id,
        event_type="self_report",
        source="user",
        occurred_at=utcnow(),
        evidence={
            "rating": rating,
            "comment_preview": _preview(comment, COMMENT_CHARS),
        },
    )
    session.add(event)
    return event


async def record_assessment_event(
    session: AsyncSession,
    *,
    course: Course,
    assessment: Assessment,
    result: AssessmentResult,
) -> LearningEvent:
    detail = result.detail or {}
    errors = [str(item)[:120] for item in (detail.get("errors") or []) if str(item).strip()][:5]
    point_names = [
        str(item.get("name"))[:80]
        for item in (detail.get("knowledge_points") or [])
        if isinstance(item, dict) and item.get("name")
    ][:10]
    event = LearningEvent(
        school_id=course.school_id,
        student_id=result.student_id,
        course_id=course.id,
        assessment_id=assessment.id,
        event_type="quiz_result" if assessment.type == "quiz" else "homework_result",
        source="system",
        occurred_at=as_utc(result.submitted_at) or utcnow(),
        evidence={
            "assessment_title": assessment.title,
            "assessment_type": assessment.type,
            "score": result.score,
            "max_score": result.max_score,
            "ratio": _ratio(result.score, result.max_score),
            "errors": errors,
            "knowledge_points": point_names,
        },
    )
    session.add(event)
    return event


# ---------------------------------------------------------------------------
# 访问审计
# ---------------------------------------------------------------------------


async def log_access(
    session: AsyncSession,
    *,
    actor: User,
    scope: str,
    purpose: str,
    endpoint: str,
    course_id: str | None = None,
    subject_student_id: str | None = None,
    result_count: int = 0,
    commit: bool = True,
) -> LearningAccessLog:
    row = LearningAccessLog(
        actor_id=actor.id,
        actor_role=actor.role,
        subject_student_id=subject_student_id,
        course_id=course_id,
        scope=scope,
        purpose=purpose,
        endpoint=endpoint[:120],
        result_count=max(0, int(result_count)),
        occurred_at=utcnow(),
    )
    session.add(row)
    if commit:
        await session.commit()
    return row


# ---------------------------------------------------------------------------
# 个人学情
# ---------------------------------------------------------------------------


def _window(days: int) -> tuple[datetime, datetime]:
    end = utcnow()
    return end - timedelta(days=max(1, days)), end


def _event_counts(events: list[LearningEvent]) -> dict[str, int]:
    counts = Counter(event.event_type for event in events)
    return {key: int(value) for key, value in sorted(counts.items())}


async def build_student_overview(
    session: AsyncSession,
    *,
    student: User,
    days: int = 30,
    course_id: str | None = None,
) -> dict[str, Any]:
    start, end = _window(days)
    stmt = select(LearningEvent).where(
        LearningEvent.student_id == student.id,
        LearningEvent.occurred_at >= start,
        LearningEvent.occurred_at <= end,
    )
    if course_id:
        stmt = stmt.where(LearningEvent.course_id == course_id)
    events = list(
        (
            await session.execute(
                stmt.order_by(LearningEvent.occurred_at.desc()).limit(2000)
            )
        )
        .scalars()
        .all()
    )

    result_stmt = (
        select(AssessmentResult, Assessment)
        .join(Assessment, AssessmentResult.assessment_id == Assessment.id)
        .where(AssessmentResult.student_id == student.id)
        .order_by(AssessmentResult.created_at.desc())
        .limit(200)
    )
    if course_id:
        result_stmt = result_stmt.where(Assessment.course_id == course_id)
    results = list((await session.execute(result_stmt)).all())
    results = [
        (result, assessment)
        for result, assessment in results
        if (as_utc(result.submitted_at) or as_utc(result.created_at) or start) >= start
    ]

    course_ids = {event.course_id for event in events}
    course_ids |= {assessment.course_id for _, assessment in results}
    names = await _course_names(session, course_ids)

    point_ids = {event.knowledge_point_id for event in events if event.knowledge_point_id}
    point_names: dict[str, str] = {}
    if point_ids:
        rows = await session.execute(
            select(KnowledgePoint.id, KnowledgePoint.name).where(
                KnowledgePoint.id.in_(point_ids)
            )
        )
        point_names = dict(rows.all())

    per_course: dict[str, int] = defaultdict(int)
    for event in events:
        per_course[event.course_id] += 1

    recent_events = [
        {
            "id": event.id,
            "event_type": event.event_type,
            "event_label": EVENT_TYPE_LABELS.get(event.event_type, event.event_type),
            "source": event.source,
            "occurred_at": (as_utc(event.occurred_at) or end).isoformat(),
            "course_id": event.course_id,
            "course_name": names.get(event.course_id),
            "knowledge_point": point_names.get(event.knowledge_point_id or ""),
            "summary": _event_summary(event),
        }
        for event in events[:20]
    ]

    # 重复提问：按归一化哈希计数，>=2 次视为反复出现的疑问（行为信号，不是掌握度）
    question_groups: dict[str, dict[str, Any]] = {}
    for event in events:
        if event.event_type != "question":
            continue
        evidence = event.evidence or {}
        key = evidence.get("question_hash")
        if not key:
            continue
        group = question_groups.setdefault(
            key,
            {
                "question_preview": evidence.get("question_preview"),
                "count": 0,
                "first_at": as_utc(event.occurred_at) or end,
                "last_at": as_utc(event.occurred_at) or end,
                "course_id": event.course_id,
                "course_name": names.get(event.course_id),
                "knowledge_point": point_names.get(event.knowledge_point_id or ""),
            },
        )
        group["count"] += 1
        occurred = as_utc(event.occurred_at) or end
        group["first_at"] = min(group["first_at"], occurred)
        group["last_at"] = max(group["last_at"], occurred)
    repeated = sorted(
        (item for item in question_groups.values() if item["count"] >= 2),
        key=lambda item: item["count"],
        reverse=True,
    )[:10]
    for item in repeated:
        item["first_at"] = item["first_at"].isoformat()
        item["last_at"] = item["last_at"].isoformat()

    assessments: list[dict[str, Any]] = []
    review_points: list[dict[str, Any]] = []
    type_stats: dict[str, list[float]] = defaultdict(list)
    for result, assessment in results:
        ratio = _ratio(result.score, result.max_score)
        entry = {
            "assessment_id": assessment.id,
            "title": assessment.title,
            "type": assessment.type,
            "status": assessment.status,
            "course_id": assessment.course_id,
            "course_name": names.get(assessment.course_id),
            "score": result.score,
            "max_score": result.max_score,
            "ratio": ratio,
            "feedback": _preview(result.feedback, COMMENT_CHARS),
            "submitted_at": (
                as_utc(result.submitted_at) or as_utc(result.created_at) or end
            ).isoformat(),
        }
        assessments.append(entry)
        if ratio is not None:
            type_stats[assessment.type].append(ratio)
            if ratio < REVIEW_RATIO_THRESHOLD:
                review_points.append(entry)

    assessment_summary = {
        key: {
            "count": len(values),
            "avg_ratio": round(sum(values) / len(values), 3),
        }
        for key, values in type_stats.items()
    }

    self_reports = [
        {
            "occurred_at": (as_utc(event.occurred_at) or end).isoformat(),
            "rating": (event.evidence or {}).get("rating"),
            "comment": (event.evidence or {}).get("comment_preview"),
            "course_name": names.get(event.course_id),
        }
        for event in events
        if event.event_type == "self_report"
    ][:10]
    rating_counts = Counter(
        (event.evidence or {}).get("rating")
        for event in events
        if event.event_type == "feedback"
    )
    feedback_ratings = {
        "up": int(rating_counts.get(1, 0)),
        "neutral": int(rating_counts.get(0, 0)),
        "down": int(rating_counts.get(-1, 0)),
    }

    insufficient = not events and not results
    return {
        "student_id": student.id,
        "course_id": course_id,
        "days": max(1, days),
        "window": {"start": start.isoformat(), "end": end.isoformat()},
        "total_events": len(events),
        "event_counts": _event_counts(events),
        "active_courses": [
            {"course_id": cid, "course_name": names.get(cid), "event_count": count}
            for cid, count in sorted(per_course.items(), key=lambda item: -item[1])
        ],
        "recent_events": recent_events,
        "repeated_questions": repeated,
        "review_points": review_points[:10],
        "assessments": assessments[:20],
        "assessment_summary": assessment_summary,
        "self_reports": self_reports,
        "feedback_ratings": feedback_ratings,
        "data_insufficient": insufficient,
        "message": (
            "暂无学习记录：需要学生加入课程、在课程问答中提问，或教师录入测评结果。"
            if insufficient
            else None
        ),
        "metric_labels": METRIC_LABELS,
        "limitations": [
            "提问次数与对话反馈只代表交互行为，不等同于知识掌握程度。",
            "需复习项仅来自教师录入的测验/作业得分率（低于 60%），不含模型推断。",
        ],
    }


# ---------------------------------------------------------------------------
# 班级学情
# ---------------------------------------------------------------------------


async def build_course_overview(
    session: AsyncSession,
    *,
    course: Course,
    days: int = 30,
) -> dict[str, Any]:
    start, end = _window(days)

    member_rows = (
        await session.execute(
            select(CourseMember.user_id).where(
                CourseMember.course_id == course.id,
                CourseMember.left_at.is_(None),
            )
        )
    ).scalars()
    member_ids = list(member_rows)

    events = list(
        (
            await session.execute(
                select(LearningEvent)
                .where(
                    LearningEvent.course_id == course.id,
                    LearningEvent.occurred_at >= start,
                    LearningEvent.occurred_at <= end,
                )
                .order_by(LearningEvent.occurred_at.asc())
                .limit(5000)
            )
        )
        .scalars()
        .all()
    )

    results_rows = list(
        (
            await session.execute(
                select(AssessmentResult, Assessment)
                .join(Assessment, AssessmentResult.assessment_id == Assessment.id)
                .where(Assessment.course_id == course.id)
                .order_by(AssessmentResult.created_at.desc())
                .limit(500)
            )
        ).all()
    )
    results_rows = [
        (result, assessment)
        for result, assessment in results_rows
        if (as_utc(result.submitted_at) or as_utc(result.created_at) or start) >= start
    ]

    assessments_rows = list(
        (
            await session.execute(
                select(Assessment)
                .where(Assessment.course_id == course.id)
                .order_by(Assessment.created_at.desc())
            )
        )
        .scalars()
        .all()
    )

    point_ids = {event.knowledge_point_id for event in events if event.knowledge_point_id}
    point_names: dict[str, str] = {}
    if point_ids:
        rows = await session.execute(
            select(KnowledgePoint.id, KnowledgePoint.name).where(
                KnowledgePoint.id.in_(point_ids)
            )
        )
        point_names = dict(rows.all())

    kp_questions: dict[str, dict[str, Any]] = {}
    unlabeled = 0
    active_students = {event.student_id for event in events}
    for event in events:
        if event.event_type != "question":
            continue
        if not event.knowledge_point_id:
            unlabeled += 1
            continue
        item = kp_questions.setdefault(
            event.knowledge_point_id,
            {
                "knowledge_point_id": event.knowledge_point_id,
                "name": point_names.get(event.knowledge_point_id),
                "question_count": 0,
                "students": set(),
            },
        )
        item["question_count"] += 1
        item["students"].add(event.student_id)
    knowledge_point_distribution = sorted(
        (
            {
                "knowledge_point_id": item["knowledge_point_id"],
                "name": item["name"],
                "question_count": item["question_count"],
                "student_count": len(item["students"]),
            }
            for item in kp_questions.values()
        ),
        key=lambda item: item["question_count"],
        reverse=True,
    )

    # 各测评提交数与平均得分率
    per_assessment: dict[str, list[float]] = defaultdict(list)
    error_counter: Counter[str] = Counter()
    weak_points: dict[str, dict[str, Any]] = {}
    for result, assessment in results_rows:
        ratio = _ratio(result.score, result.max_score)
        if ratio is not None:
            per_assessment[assessment.id].append(ratio)
        detail = result.detail or {}
        for item in detail.get("errors") or []:
            text = str(item).strip()
            if text:
                error_counter[text[:120]] += 1
        for point in detail.get("knowledge_points") or []:
            if not isinstance(point, dict) or not point.get("name"):
                continue
            point_ratio = _ratio(point.get("score"), point.get("max_score"))
            if point_ratio is None or point_ratio >= REVIEW_RATIO_THRESHOLD:
                continue
            entry = weak_points.setdefault(
                str(point["name"])[:80],
                {"name": str(point["name"])[:80], "attempts": 0, "ratios": [], "students": set()},
            )
            entry["attempts"] += 1
            entry["ratios"].append(point_ratio)
            entry["students"].add(result.student_id)

    member_count = len(member_ids)
    assessment_summary = [
        {
            "assessment_id": assessment.id,
            "title": assessment.title,
            "type": assessment.type,
            "status": assessment.status,
            "total_score": assessment.total_score,
            "submitted_count": len(per_assessment.get(assessment.id, [])),
            "member_count": member_count,
            "avg_ratio": (
                round(
                    sum(per_assessment[assessment.id])
                    / len(per_assessment[assessment.id]),
                    3,
                )
                if per_assessment.get(assessment.id)
                else None
            ),
        }
        for assessment in assessments_rows
    ]

    rating_counts = Counter(
        (event.evidence or {}).get("rating")
        for event in events
        if event.event_type == "feedback"
    )
    self_report_comments = [
        {
            "occurred_at": (as_utc(event.occurred_at) or end).isoformat(),
            "rating": (event.evidence or {}).get("rating"),
            "comment": (event.evidence or {}).get("comment_preview"),
        }
        for event in events
        if event.event_type == "self_report"
    ][:20]

    # 趋势：按 UTC 日期聚合事件数与测评平均得分率
    trend_events: dict[str, int] = defaultdict(int)
    trend_students: dict[str, set[str]] = defaultdict(set)
    for event in events:
        day = (as_utc(event.occurred_at) or end).date().isoformat()
        trend_events[day] += 1
        trend_students[day].add(event.student_id)
    trend_ratios: dict[str, list[float]] = defaultdict(list)
    for result, _assessment in results_rows:
        ratio = _ratio(result.score, result.max_score)
        occurred = as_utc(result.submitted_at) or as_utc(result.created_at)
        if ratio is None or occurred is None:
            continue
        trend_ratios[occurred.date().isoformat()].append(ratio)
    trend = [
        {
            "date": day,
            "events": trend_events.get(day, 0),
            "active_students": len(trend_students.get(day, set())),
            "avg_assessment_ratio": (
                round(sum(trend_ratios[day]) / len(trend_ratios[day]), 3)
                if trend_ratios.get(day)
                else None
            ),
        }
        for day in sorted(set(trend_events) | set(trend_ratios))
    ]

    insufficient = not events and not results_rows
    has_objective = bool(results_rows)
    has_dialogue = any(
        event.event_type in ("question", "feedback") for event in events
    )
    has_self_report = any(event.event_type == "self_report" for event in events)

    return {
        "course": {
            "id": course.id,
            "name": course.name,
            "term": course.term,
            "class_name": course.class_name,
        },
        "days": max(1, days),
        "window": {"start": start.isoformat(), "end": end.isoformat()},
        "member_count": member_count,
        "active_student_count": len(active_students),
        "total_events": len(events),
        "event_counts": _event_counts(events),
        "knowledge_point_distribution": knowledge_point_distribution,
        "unlabeled_question_count": unlabeled,
        "assessments": assessment_summary,
        "common_errors": [
            {"error": text, "count": count}
            for text, count in error_counter.most_common(10)
        ],
        "feedback": {
            "rating_counts": {
                "up": int(rating_counts.get(1, 0)),
                "neutral": int(rating_counts.get(0, 0)),
                "down": int(rating_counts.get(-1, 0)),
            },
            "self_reports": self_report_comments,
        },
        "weak_knowledge_points": sorted(
            (
                {
                    "name": item["name"],
                    "attempts": item["attempts"],
                    "student_count": len(item["students"]),
                    "avg_ratio": round(sum(item["ratios"]) / len(item["ratios"]), 3),
                }
                for item in weak_points.values()
            ),
            key=lambda item: item["avg_ratio"],
        ),
        "trend": trend,
        "data_insufficient": insufficient,
        "message": (
            "该课程在统计窗口内没有学习事件或测评结果，暂不展示学情统计。"
            if insufficient
            else None
        ),
        "sources": {
            "objective_assessment": {
                "label": METRIC_LABELS["objective_assessment"],
                "available": has_objective,
                "count": len(results_rows),
            },
            "dialogue_difficulty": {
                "label": METRIC_LABELS["dialogue_difficulty"],
                "available": has_dialogue,
                "question_count": int(
                    sum(1 for event in events if event.event_type == "question")
                ),
            },
            "self_report": {
                "label": METRIC_LABELS["self_report"],
                "available": has_self_report,
                "count": len(self_report_comments),
            },
            "model_inference": {
                "label": METRIC_LABELS["model_inference"],
                "used": False,
            },
        },
        "metric_labels": METRIC_LABELS,
        "limitations": [
            "提问分布只统计能按名称匹配到课程知识点的提问；未匹配的提问单独计数。",
            "薄弱知识点仅来自教师录入测评中按知识点拆分的得分，未提供拆分时不生成结论。",
            "提问次数、反馈与自述均不参与掌握度计算。",
        ],
    }


# ---------------------------------------------------------------------------
# 数据删除与保留期清理
# ---------------------------------------------------------------------------


async def delete_student_events(
    session: AsyncSession, *, student_id: str, course_id: str | None = None
) -> int:
    stmt = delete(LearningEvent).where(LearningEvent.student_id == student_id)
    if course_id:
        stmt = stmt.where(LearningEvent.course_id == course_id)
    result = await session.execute(stmt)
    await session.commit()
    return int(result.rowcount or 0)


async def purge_expired_events(
    session: AsyncSession, *, before: datetime | None = None
) -> int:
    cutoff = before or (
        utcnow() - timedelta(days=max(1, settings.learning_event_retention_days))
    )
    result = await session.execute(
        delete(LearningEvent).where(LearningEvent.occurred_at < cutoff)
    )
    await session.commit()
    return int(result.rowcount or 0)
