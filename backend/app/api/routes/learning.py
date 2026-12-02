from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_admin, require_roles
from app.core.config import settings
from app.db.session import get_session
from app.models import (
    Assessment,
    AssessmentResult,
    Course,
    CourseMember,
    LearningAccessLog,
    LearningEvent,
    User,
)
from app.schemas.learning import (
    AssessmentCreateRequest,
    AssessmentResultsRequest,
    PurgeRequest,
    SelfReportRequest,
)
from app.security.roles import STUDENT, TEACHER
from app.security.sessions import AuthenticatedSession
from app.security.timeutil import as_utc, utcnow
from app.services import learning_service

router = APIRouter(tags=["learning"])
admin_router = APIRouter(prefix="/admin/learning", tags=["admin-learning"])


async def _load_course(db: AsyncSession, course_id: str) -> Course:
    course = await db.get(Course, course_id)
    if course is None or course.deleted_at is not None:
        raise HTTPException(status_code=404, detail="课程不存在")
    return course


async def _active_membership(
    db: AsyncSession, course_id: str, user_id: str
) -> CourseMember | None:
    return (
        await db.execute(
            select(CourseMember).where(
                CourseMember.course_id == course_id,
                CourseMember.user_id == user_id,
                CourseMember.left_at.is_(None),
            )
        )
    ).scalar_one_or_none()


async def _require_member(db: AsyncSession, course_id: str, user: User) -> Course:
    course = await _load_course(db, course_id)
    member = await _active_membership(db, course.id, user.id)
    if member is None:
        raise HTTPException(status_code=403, detail="你不在该课程中，无法查看该课程学情")
    return course


async def _require_owned_course(db: AsyncSession, course_id: str, user: User) -> Course:
    course = await _load_course(db, course_id)
    if course.teacher_id != user.id:
        raise HTTPException(status_code=403, detail="只能查看自己负责课程的学情")
    return course


# ---------------------------------------------------------------------------
# 学生：个人学情
# ---------------------------------------------------------------------------


@router.get("/learning/me/overview")
async def my_overview(
    days: int = Query(default=30, ge=1, le=365),
    course_id: str | None = Query(default=None),
    ctx: AuthenticatedSession = Depends(require_roles(STUDENT)),
    db: AsyncSession = Depends(get_session),
) -> dict:
    user = ctx.user
    if course_id:
        await _require_member(db, course_id, user)
    data = await learning_service.build_student_overview(
        db, student=user, days=days, course_id=course_id or None
    )
    await learning_service.log_access(
        db,
        actor=user,
        scope="personal",
        purpose="self_view",
        endpoint="GET /api/learning/me/overview",
        course_id=course_id or None,
        subject_student_id=user.id,
        result_count=data["total_events"],
    )
    return data


@router.get("/learning/me/events")
async def my_events(
    limit: int = Query(default=50, ge=1, le=200),
    course_id: str | None = Query(default=None),
    ctx: AuthenticatedSession = Depends(require_roles(STUDENT)),
    db: AsyncSession = Depends(get_session),
) -> dict:
    user = ctx.user
    if course_id:
        await _require_member(db, course_id, user)
    stmt = select(LearningEvent).where(LearningEvent.student_id == user.id)
    if course_id:
        stmt = stmt.where(LearningEvent.course_id == course_id)
    rows = list(
        (
            await db.execute(
                stmt.order_by(LearningEvent.occurred_at.desc()).limit(limit)
            )
        )
        .scalars()
        .all()
    )
    course_ids = {row.course_id for row in rows}
    names = {}
    if course_ids:
        names = dict(
            (await db.execute(select(Course.id, Course.name).where(Course.id.in_(course_ids)))).all()
        )
    await learning_service.log_access(
        db,
        actor=user,
        scope="personal",
        purpose="self_events",
        endpoint="GET /api/learning/me/events",
        course_id=course_id or None,
        subject_student_id=user.id,
        result_count=len(rows),
    )
    return {
        "count": len(rows),
        "events": [
            {
                "id": row.id,
                "event_type": row.event_type,
                "event_label": learning_service.EVENT_TYPE_LABELS.get(
                    row.event_type, row.event_type
                ),
                "source": row.source,
                "occurred_at": (as_utc(row.occurred_at) or utcnow()).isoformat(),
                "course_id": row.course_id,
                "course_name": names.get(row.course_id),
                "summary": learning_service._event_summary(row),
            }
            for row in rows
        ],
    }


@router.get("/learning/me/assessments")
async def my_assessments(
    ctx: AuthenticatedSession = Depends(require_roles(STUDENT)),
    db: AsyncSession = Depends(get_session),
) -> dict:
    user = ctx.user
    data = await learning_service.build_student_overview(db, student=user, days=3650)
    await learning_service.log_access(
        db,
        actor=user,
        scope="personal",
        purpose="self_assessments",
        endpoint="GET /api/learning/me/assessments",
        subject_student_id=user.id,
        result_count=len(data["assessments"]),
    )
    return {
        "assessments": data["assessments"],
        "assessment_summary": data["assessment_summary"],
        "review_points": data["review_points"],
        "data_insufficient": data["data_insufficient"],
    }


@router.post("/learning/me/feedback", status_code=status.HTTP_201_CREATED)
async def submit_self_report(
    payload: SelfReportRequest,
    ctx: AuthenticatedSession = Depends(require_roles(STUDENT)),
    db: AsyncSession = Depends(get_session),
) -> dict:
    user = ctx.user
    course = await _require_member(db, payload.course_id, user)
    event = await learning_service.record_self_report(
        db,
        course=course,
        student=user,
        rating=payload.rating,
        comment=payload.comment.strip(),
    )
    await db.commit()
    await db.refresh(event)
    return {
        "id": event.id,
        "event_type": event.event_type,
        "occurred_at": (as_utc(event.occurred_at) or utcnow()).isoformat(),
        "course_id": course.id,
    }


@router.delete("/learning/me", status_code=status.HTTP_200_OK)
async def delete_my_events(
    course_id: str | None = Query(default=None),
    ctx: AuthenticatedSession = Depends(require_roles(STUDENT)),
    db: AsyncSession = Depends(get_session),
) -> dict:
    user = ctx.user
    if course_id:
        await _require_member(db, course_id, user)
    deleted = await learning_service.delete_student_events(
        db, student_id=user.id, course_id=course_id or None
    )
    await learning_service.log_access(
        db,
        actor=user,
        scope="personal",
        purpose="self_delete",
        endpoint="DELETE /api/learning/me",
        course_id=course_id or None,
        subject_student_id=user.id,
        result_count=deleted,
    )
    return {
        "deleted_events": deleted,
        "course_id": course_id or None,
        "note": "已删除个人学习事件；教师已录入的测评成绩不属于学生事件，需联系教师处理。",
    }


# ---------------------------------------------------------------------------
# 教师：班级学情与测评录入
# ---------------------------------------------------------------------------


@router.get("/courses/{course_id}/learning/overview")
async def course_overview(
    course_id: str,
    days: int = Query(default=30, ge=1, le=365),
    ctx: AuthenticatedSession = Depends(require_roles(TEACHER)),
    db: AsyncSession = Depends(get_session),
) -> dict:
    course = await _require_owned_course(db, course_id, ctx.user)
    data = await learning_service.build_course_overview(db, course=course, days=days)
    await learning_service.log_access(
        db,
        actor=ctx.user,
        scope="class",
        purpose="teacher_view",
        endpoint="GET /api/courses/{id}/learning/overview",
        course_id=course.id,
        result_count=data["total_events"],
    )
    return data


@router.post(
    "/courses/{course_id}/assessments", status_code=status.HTTP_201_CREATED
)
async def create_assessment(
    course_id: str,
    payload: AssessmentCreateRequest,
    ctx: AuthenticatedSession = Depends(require_roles(TEACHER)),
    db: AsyncSession = Depends(get_session),
) -> dict:
    course = await _require_owned_course(db, course_id, ctx.user)
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=400, detail="测评标题不能为空")
    assessment = Assessment(
        course_id=course.id,
        type=payload.type,
        title=title,
        total_score=payload.total_score,
        status=payload.status,
        published_at=utcnow() if payload.status == "published" else None,
        created_by=ctx.user.id,
        settings={},
    )
    db.add(assessment)
    await db.commit()
    await db.refresh(assessment)
    return _assessment_out(assessment, submitted_count=0)


@router.get("/courses/{course_id}/assessments")
async def list_assessments(
    course_id: str,
    ctx: AuthenticatedSession = Depends(require_roles(TEACHER)),
    db: AsyncSession = Depends(get_session),
) -> dict:
    course = await _require_owned_course(db, course_id, ctx.user)
    rows = list(
        (
            await db.execute(
                select(Assessment)
                .where(Assessment.course_id == course.id)
                .order_by(Assessment.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    counts = dict(
        (
            await db.execute(
                select(AssessmentResult.assessment_id, func.count())
                .where(AssessmentResult.assessment_id.in_([row.id for row in rows]))
                .group_by(AssessmentResult.assessment_id)
            )
        ).all()
    ) if rows else {}
    await learning_service.log_access(
        db,
        actor=ctx.user,
        scope="class",
        purpose="assessment_list",
        endpoint="GET /api/courses/{id}/assessments",
        course_id=course.id,
        result_count=len(rows),
    )
    return {
        "course_id": course.id,
        "assessments": [
            _assessment_out(row, submitted_count=int(counts.get(row.id, 0)))
            for row in rows
        ],
    }


@router.post("/assessments/{assessment_id}/results")
async def submit_assessment_results(
    assessment_id: str,
    payload: AssessmentResultsRequest,
    ctx: AuthenticatedSession = Depends(require_roles(TEACHER)),
    db: AsyncSession = Depends(get_session),
) -> dict:
    assessment = await db.get(Assessment, assessment_id)
    if assessment is None:
        raise HTTPException(status_code=404, detail="测评不存在")
    course = await _require_owned_course(db, assessment.course_id, ctx.user)
    if assessment.status == "closed":
        raise HTTPException(status_code=409, detail="测评已关闭，不能继续录入成绩")

    member_ids = set(
        (
            await db.execute(
                select(CourseMember.user_id).where(
                    CourseMember.course_id == course.id,
                    CourseMember.left_at.is_(None),
                )
            )
        )
        .scalars()
        .all()
    )

    saved: list[tuple[AssessmentResult, float]] = []
    for item in payload.results:
        max_score = item.max_score if item.max_score is not None else assessment.total_score
        if item.student_id not in member_ids:
            raise HTTPException(
                status_code=400, detail=f"学生 {item.student_id} 不在该课程中"
            )
        if item.score < 0 or item.score > max_score:
            raise HTTPException(
                status_code=400, detail=f"得分必须在 0 到 {max_score} 之间"
            )
        _validate_detail(item.detail)

        result = (
            await db.execute(
                select(AssessmentResult).where(
                    AssessmentResult.assessment_id == assessment.id,
                    AssessmentResult.student_id == item.student_id,
                )
            )
        ).scalar_one_or_none()
        if result is None:
            result = AssessmentResult(
                assessment_id=assessment.id,
                student_id=item.student_id,
                score=item.score,
                max_score=max_score,
            )
            db.add(result)
        result.score = item.score
        result.max_score = max_score
        result.feedback = (item.feedback or "").strip() or None
        result.detail = item.detail or {}
        result.submitted_at = item.submitted_at or utcnow()
        await db.flush()
        saved.append((result, max_score))

    for result, _max_score in saved:
        await learning_service.record_assessment_event(
            db, course=course, assessment=assessment, result=result
        )
    await db.commit()

    await learning_service.log_access(
        db,
        actor=ctx.user,
        scope="class",
        purpose="assessment_entry",
        endpoint="POST /api/assessments/{id}/results",
        course_id=course.id,
        result_count=len(saved),
    )
    return {
        "assessment_id": assessment.id,
        "saved": len(saved),
        "student_ids": [result.student_id for result, _ in saved],
    }


@router.get("/assessments/{assessment_id}/results")
async def list_assessment_results(
    assessment_id: str,
    ctx: AuthenticatedSession = Depends(require_roles(TEACHER)),
    db: AsyncSession = Depends(get_session),
) -> dict:
    assessment = await db.get(Assessment, assessment_id)
    if assessment is None:
        raise HTTPException(status_code=404, detail="测评不存在")
    course = await _require_owned_course(db, assessment.course_id, ctx.user)
    rows = list(
        (
            await db.execute(
                select(AssessmentResult, User.name, User.student_no)
                .join(User, AssessmentResult.student_id == User.id)
                .where(AssessmentResult.assessment_id == assessment.id)
                .order_by(AssessmentResult.created_at.desc())
            )
        ).all()
    )
    await learning_service.log_access(
        db,
        actor=ctx.user,
        scope="class",
        purpose="assessment_results",
        endpoint="GET /api/assessments/{id}/results",
        course_id=course.id,
        result_count=len(rows),
    )
    return {
        "assessment": _assessment_out(assessment, submitted_count=len(rows)),
        "results": [
            {
                "student_id": result.student_id,
                "student_name": name,
                "student_no": student_no,
                "score": result.score,
                "max_score": result.max_score,
                "ratio": learning_service._ratio(result.score, result.max_score),
                "feedback": result.feedback,
                "detail": result.detail or {},
                "submitted_at": (
                    as_utc(result.submitted_at) or as_utc(result.created_at) or utcnow()
                ).isoformat(),
            }
            for result, name, student_no in rows
        ],
    }


def _validate_detail(detail: dict) -> None:
    errors = detail.get("errors") or []
    if not isinstance(errors, list) or any(not isinstance(item, str) for item in errors):
        raise HTTPException(status_code=400, detail="detail.errors 必须是字符串数组")
    points = detail.get("knowledge_points") or []
    if not isinstance(points, list):
        raise HTTPException(
            status_code=400, detail="detail.knowledge_points 必须是对象数组"
        )
    for point in points:
        if not isinstance(point, dict) or not point.get("name"):
            raise HTTPException(
                status_code=400, detail="detail.knowledge_points 每项必须包含 name"
            )
        if not isinstance(point.get("score"), (int, float)) or not isinstance(
            point.get("max_score"), (int, float)
        ):
            raise HTTPException(
                status_code=400,
                detail="detail.knowledge_points 每项必须包含数值 score/max_score",
            )


def _assessment_out(assessment: Assessment, *, submitted_count: int) -> dict:
    return {
        "id": assessment.id,
        "course_id": assessment.course_id,
        "type": assessment.type,
        "title": assessment.title,
        "total_score": assessment.total_score,
        "status": assessment.status,
        "published_at": (
            as_utc(assessment.published_at).isoformat()
            if assessment.published_at
            else None
        ),
        "submitted_count": submitted_count,
        "created_at": (as_utc(assessment.created_at) or utcnow()).isoformat(),
    }


# ---------------------------------------------------------------------------
# 管理员：访问审计与保留期清理（不读取课程内容）
# ---------------------------------------------------------------------------


@admin_router.get("/access-logs")
async def list_access_logs(
    limit: int = Query(default=100, ge=1, le=500),
    course_id: str | None = Query(default=None),
    actor_id: str | None = Query(default=None),
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> dict:
    stmt = select(LearningAccessLog).order_by(LearningAccessLog.occurred_at.desc())
    if course_id:
        stmt = stmt.where(LearningAccessLog.course_id == course_id)
    if actor_id:
        stmt = stmt.where(LearningAccessLog.actor_id == actor_id)
    rows = list((await db.execute(stmt.limit(limit))).scalars().all())
    actor_ids = {row.actor_id for row in rows if row.actor_id}
    names: dict[str, str] = {}
    if actor_ids:
        names = dict(
            (await db.execute(select(User.id, User.name).where(User.id.in_(actor_ids)))).all()
        )
    return {
        "count": len(rows),
        "logs": [
            {
                "id": row.id,
                "actor_id": row.actor_id,
                "actor_name": names.get(row.actor_id or ""),
                "actor_role": row.actor_role,
                "subject_student_id": row.subject_student_id,
                "course_id": row.course_id,
                "scope": row.scope,
                "purpose": row.purpose,
                "endpoint": row.endpoint,
                "result_count": row.result_count,
                "occurred_at": (as_utc(row.occurred_at) or utcnow()).isoformat(),
            }
            for row in rows
        ],
        "note": "管理员可查看访问审计元数据，但不能查看课程学情内容。",
    }


@admin_router.post("/purge")
async def purge_learning_events(
    payload: PurgeRequest,
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> dict:
    before: datetime | None = payload.before or (
        utcnow() - timedelta(days=max(1, settings.learning_event_retention_days))
    )
    deleted = await learning_service.purge_expired_events(db, before=before)
    return {
        "deleted_events": deleted,
        "before": before.isoformat(),
        "retention_days": settings.learning_event_retention_days,
    }
