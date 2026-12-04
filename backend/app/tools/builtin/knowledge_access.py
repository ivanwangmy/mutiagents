"""课程级知识工具共享的访问控制。

只做两件事：解析当前对话绑定的课程、校验当前用户是否可读该课程。
权限口径与课程画像工具保持一致：管理员可读本校课程，教师只能读自己
负责的课程，学生只能读已加入的课程。
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Conversation, Course, CourseMember, User
from app.security.roles import PLATFORM_ADMIN, STUDENT, TEACHER


async def resolve_course(
    db: AsyncSession,
    *,
    user: User,
    course_id: str | None,
    conversation_id: str | None,
) -> tuple[Course | None, str | None]:
    """返回（课程, 拒绝原因）；成功时原因为 None。"""
    target = (course_id or "").strip() or None
    if not target and conversation_id:
        conversation = await db.get(Conversation, conversation_id)
        target = conversation.course_id if conversation else None
    if not target:
        return None, "course_required"
    course = await db.get(Course, target)
    if (
        course is None
        or course.deleted_at is not None
        or course.school_id != user.school_id
    ):
        return None, "course_not_found"
    if not await can_read_course(db, user=user, course=course):
        return None, "course_forbidden"
    return course, None


async def can_read_course(db: AsyncSession, *, user: User, course: Course) -> bool:
    if course.school_id != user.school_id or course.deleted_at is not None:
        return False
    if user.role == PLATFORM_ADMIN:
        return True
    if user.role == TEACHER:
        return course.teacher_id == user.id
    if user.role == STUDENT:
        member = (
            await db.execute(
                select(CourseMember.id).where(
                    CourseMember.course_id == course.id,
                    CourseMember.user_id == user.id,
                    CourseMember.left_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        return member is not None
    return False
