"""学生教学偏好：显式选择、默认自动。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Course, CourseMember, LearnerPreference, User
from app.security.roles import PLATFORM_ADMIN, TEACHER

PREFERENCE_LABELS = {
    "auto": "自动选择",
    "concept_first": "先讲概念",
    "with_examples": "结合例题",
    "with_graphs": "结合图形",
    "with_cases": "结合案例",
    "with_code": "结合代码",
    "step_by_step": "逐步推导",
    "hint_first": "先给提示",
    "full_answer": "直接给完整答案",
}


class PreferenceError(ValueError):
    pass


async def _can_bind_course(
    db: AsyncSession, *, user: User, course_id: str
) -> bool:
    course = await db.get(Course, course_id)
    if course is None or course.deleted_at is not None:
        return False
    if course.school_id != user.school_id:
        return False
    if user.role == PLATFORM_ADMIN:
        return True
    if user.role == TEACHER:
        return course.teacher_id == user.id
    member = (
        await db.execute(
            select(CourseMember.id).where(
                CourseMember.course_id == course_id,
                CourseMember.user_id == user.id,
                CourseMember.left_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    return member is not None


async def set_preference(
    db: AsyncSession,
    *,
    user: User,
    style: str,
    preferences: dict[str, Any] | None = None,
    course_id: str | None = None,
) -> LearnerPreference:
    if style not in PREFERENCE_LABELS:
        raise PreferenceError("不支持的教学偏好")
    if course_id and not await _can_bind_course(db, user=user, course_id=course_id):
        raise PreferenceError("不能为无权访问的课程设置教学偏好")
    conditions = [
        LearnerPreference.user_id == user.id,
        LearnerPreference.course_id == course_id,
    ]
    row = (
        await db.execute(select(LearnerPreference).where(*conditions))
    ).scalar_one_or_none()
    if row is None:
        row = LearnerPreference(
            school_id=user.school_id,
            user_id=user.id,
            course_id=course_id,
            style=style,
            preferences=dict(preferences or {}),
        )
        db.add(row)
    else:
        row.style = style
        row.preferences = dict(preferences or {})
    await db.commit()
    return row


def preference_payload(row: LearnerPreference) -> dict[str, Any]:
    return {
        "id": row.id,
        "user_id": row.user_id,
        "course_id": row.course_id,
        "style": row.style,
        "label": PREFERENCE_LABELS.get(row.style, row.style),
        "preferences": dict(row.preferences or {}),
    }


async def get_preference(
    db: AsyncSession, *, user_id: str, course_id: str | None
) -> dict[str, Any]:
    conditions = [LearnerPreference.user_id == user_id]
    if course_id:
        conditions.append(LearnerPreference.course_id == course_id)
    row = (
        await db.execute(select(LearnerPreference).where(*conditions))
    ).scalar_one_or_none()
    if row is None:
        return {
            "id": "",
            "user_id": user_id,
            "course_id": course_id,
            "style": "auto",
            "label": PREFERENCE_LABELS["auto"],
            "preferences": {},
        }
    return preference_payload(row)
