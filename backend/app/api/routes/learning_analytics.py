"""统一学情数据 API（第二轮数据底座）。

向学生端/教师端/Mia 提供同一套数据底座视图。所有端点从认证身份解析
student_id，前端不得传他人 student_id；所有读取经 learning_data_service 权限校验。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.db.session import get_session
from app.security.roles import STUDENT, TEACHER
from app.security.sessions import AuthenticatedSession
from app.services import learning_data_service as svc

router = APIRouter(prefix="/learning-analytics", tags=["learning-analytics"])


def _handle(error: Exception) -> HTTPException:
    return HTTPException(status_code=403, detail=str(error))


# ---------------------------------------------------------------------------
# 学生端
# ---------------------------------------------------------------------------
@router.get("/me/evidence")
async def my_course_evidence(
    course_id: str = Query(...),
    days: int = Query(default=180, ge=1, le=365),
    ctx: AuthenticatedSession = Depends(require_roles(STUDENT)),
    db: AsyncSession = Depends(get_session),
) -> dict:
    """学生本人某课程的有效学习证据。"""
    try:
        return await svc.get_student_course_evidence(
            db, actor=ctx.user, student_id=ctx.user.id, course_id=course_id, days=days
        )
    except svc.LearningDataAccessError as exc:
        raise _handle(exc) from exc


@router.get("/me/concept-states")
async def my_concept_states(
    course_id: str = Query(...),
    ctx: AuthenticatedSession = Depends(require_roles(STUDENT)),
    db: AsyncSession = Depends(get_session),
) -> list[dict]:
    try:
        rows = await svc.get_student_concept_states(
            db, actor=ctx.user, student_id=ctx.user.id, course_id=course_id
        )
        return [
            {
                "knowledge_point_id": r.knowledge_point_id,
                "mastery_level": r.mastery_level,
                "confidence": r.confidence,
                "evidence_count": r.evidence_count,
                "positive_count": r.positive_count,
                "negative_count": r.negative_count,
                "independent_count": r.independent_count,
                "last_analyzed_at": r.last_analyzed_at.isoformat() if r.last_analyzed_at else None,
                "state_reason": r.state_reason,
            }
            for r in rows
        ]
    except svc.LearningDataAccessError as exc:
        raise _handle(exc) from exc


@router.get("/me/all-courses")
async def my_all_courses(
    ctx: AuthenticatedSession = Depends(require_roles(STUDENT)),
    db: AsyncSession = Depends(get_session),
) -> dict:
    try:
        return await svc.get_student_all_courses_evidence(
            db, actor=ctx.user, student_id=ctx.user.id
        )
    except svc.LearningDataAccessError as exc:
        raise _handle(exc) from exc


@router.get("/me/trends")
async def my_trends(
    course_id: str = Query(...),
    limit: int = Query(default=20, ge=1, le=100),
    ctx: AuthenticatedSession = Depends(require_roles(STUDENT)),
    db: AsyncSession = Depends(get_session),
) -> dict:
    try:
        return await svc.get_learning_trends(
            db, actor=ctx.user, scope="student", course_id=course_id,
            student_id=ctx.user.id, limit=limit,
        )
    except svc.LearningDataAccessError as exc:
        raise _handle(exc) from exc


# ---------------------------------------------------------------------------
# 教师端
# ---------------------------------------------------------------------------
@router.get("/courses/{course_id}/evidence")
async def course_evidence(
    course_id: str,
    ctx: AuthenticatedSession = Depends(require_roles(TEACHER)),
    db: AsyncSession = Depends(get_session),
) -> dict:
    """教师获取课程全部学生的有效学习数据（默认排除私聊来源）。"""
    try:
        return await svc.get_course_all_students_evidence(
            db, actor=ctx.user, course_id=course_id
        )
    except svc.LearningDataAccessError as exc:
        raise _handle(exc) from exc


@router.get("/courses/{course_id}/concept-stats")
async def course_concept_stats(
    course_id: str,
    ctx: AuthenticatedSession = Depends(require_roles(TEACHER)),
    db: AsyncSession = Depends(get_session),
) -> dict:
    try:
        return await svc.get_course_concept_stats(
            db, actor=ctx.user, course_id=course_id
        )
    except svc.LearningDataAccessError as exc:
        raise _handle(exc) from exc


@router.get("/courses/{course_id}/trends")
async def course_trends(
    course_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    ctx: AuthenticatedSession = Depends(require_roles(TEACHER)),
    db: AsyncSession = Depends(get_session),
) -> dict:
    try:
        return await svc.get_learning_trends(
            db, actor=ctx.user, scope="course", course_id=course_id, limit=limit
        )
    except svc.LearningDataAccessError as exc:
        raise _handle(exc) from exc
