from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import (
    Course,
    CourseInvitation,
    CourseMember,
    LearningEvent,
    User,
)
from app.schemas.course import CourseOut
from app.security.timeutil import as_utc, utcnow

# 去除易混淆字符（0/O、1/I）的邀请码字母表
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 10


class InvitationInvalidError(ValueError):
    """邀请码无效/过期/用尽。对外统一提示，避免探测。"""


def generate_invitation_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


def hash_invitation_code(raw_code: str) -> str:
    return hashlib.sha256(raw_code.strip().upper().encode("utf-8")).hexdigest()


def display_invitation_status(inv: CourseInvitation, now: datetime | None = None) -> str:
    now = now or utcnow()
    if inv.status != "active":
        return inv.status
    expires = as_utc(inv.expires_at)
    if expires is not None and expires <= now:
        return "expired"
    if inv.used_count >= inv.max_uses:
        return "used_up"
    return "active"


async def enrich_courses(
    db: AsyncSession, courses: list[Course], *, viewer_id: str | None = None
) -> list[CourseOut]:
    if not courses:
        return []

    ids = [course.id for course in courses]
    teacher_ids = {course.teacher_id for course in courses}

    teacher_names = dict(
        (
            await db.execute(select(User.id, User.name).where(User.id.in_(teacher_ids)))
        ).all()
    )
    member_counts = dict(
        (
            await db.execute(
                select(CourseMember.course_id, func.count())
                .where(
                    CourseMember.course_id.in_(ids),
                    CourseMember.left_at.is_(None),
                )
                .group_by(CourseMember.course_id)
            )
        ).all()
    )
    now = utcnow()
    active_invitation_courses = set(
        (
            await db.execute(
                select(CourseInvitation.course_id).where(
                    CourseInvitation.course_id.in_(ids),
                    CourseInvitation.status == "active",
                    CourseInvitation.expires_at > now,
                    CourseInvitation.used_count < CourseInvitation.max_uses,
                )
            )
        )
        .scalars()
        .all()
    )

    joined: dict[str, datetime] = {}
    if viewer_id:
        joined = dict(
            (
                await db.execute(
                    select(CourseMember.course_id, CourseMember.joined_at).where(
                        CourseMember.user_id == viewer_id,
                        CourseMember.left_at.is_(None),
                        CourseMember.course_id.in_(ids),
                    )
                )
            ).all()
        )

    return [
        CourseOut(
            id=course.id,
            name=course.name,
            term=course.term,
            class_name=course.class_name,
            status=course.status,
            description=course.description,
            teacher_id=course.teacher_id,
            teacher_name=teacher_names.get(course.teacher_id),
            curriculum_course_id=course.curriculum_course_id,
            major_id=course.major_id,
            member_count=int(member_counts.get(course.id, 0)),
            joined_at=joined.get(course.id),
            invitation_active=course.id in active_invitation_courses,
            created_at=course.created_at,
        )
        for course in courses
    ]


async def create_invitation(
    db: AsyncSession,
    *,
    course: Course,
    creator: User,
    valid_days: int | None,
    max_uses: int | None,
) -> tuple[CourseInvitation, str]:
    days = (
        valid_days if valid_days is not None else settings.invitation_default_valid_days
    )
    uses = max_uses if max_uses is not None else settings.invitation_default_max_uses
    if not settings.invitation_min_valid_days <= days <= settings.invitation_max_valid_days:
        raise ValueError(
            f"有效期必须是 {settings.invitation_min_valid_days}–"
            f"{settings.invitation_max_valid_days} 天"
        )
    if not settings.invitation_min_max_uses <= uses <= settings.invitation_max_max_uses:
        raise ValueError(
            f"最大使用次数必须是 {settings.invitation_min_max_uses}–"
            f"{settings.invitation_max_max_uses} 次"
        )

    now = utcnow()
    for _ in range(5):
        code = generate_invitation_code()
        invitation = CourseInvitation(
            course_id=course.id,
            code_hash=hash_invitation_code(code),
            code_prefix=code[:4],
            valid_days=days,
            max_uses=uses,
            used_count=0,
            expires_at=now + timedelta(days=days),
            status="active",
            created_by=creator.id,
        )
        db.add(invitation)
        try:
            async with db.begin_nested():
                await db.flush()
        except IntegrityError:
            db.expunge(invitation)
            continue
        return invitation, code
    raise ValueError("邀请码生成失败，请重试")


async def join_course_by_code(
    db: AsyncSession, *, user: User, raw_code: str
) -> tuple[Course, bool]:
    """学生使用邀请码加入课程；重复加入幂等且不扣次数。"""
    code_hash = hash_invitation_code(raw_code)
    invitation = (
        await db.execute(
            select(CourseInvitation).where(CourseInvitation.code_hash == code_hash)
        )
    ).scalar_one_or_none()
    if invitation is None:
        raise InvitationInvalidError("邀请码无效或已失效")

    course = await db.get(Course, invitation.course_id)
    if course is None or course.deleted_at is not None or course.status != "active":
        raise InvitationInvalidError("邀请码无效或已失效")

    now = utcnow()
    existing = (
        await db.execute(
            select(CourseMember).where(
                CourseMember.course_id == course.id,
                CourseMember.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if existing is not None and existing.left_at is None:
        return course, True

    if (
        invitation.status != "active"
        or (as_utc(invitation.expires_at) or now) <= now
        or invitation.used_count >= invitation.max_uses
    ):
        raise InvitationInvalidError("邀请码无效或已失效")

    # 条件更新：单条原子 SQL 保证并发下不超发
    consumed = await db.execute(
        update(CourseInvitation)
        .where(
            CourseInvitation.id == invitation.id,
            CourseInvitation.status == "active",
            CourseInvitation.used_count < CourseInvitation.max_uses,
            CourseInvitation.expires_at > now,
        )
        .values(used_count=CourseInvitation.used_count + 1)
        .execution_options(synchronize_session=False)
    )
    if int(consumed.rowcount or 0) != 1:
        raise InvitationInvalidError("邀请码无效或已失效")

    try:
        if existing is not None:
            existing.left_at = None
            existing.joined_at = now
        else:
            db.add(
                CourseMember(
                    course_id=course.id,
                    user_id=user.id,
                    member_role="student",
                    joined_at=now,
                )
            )
        db.add(
            LearningEvent(
                school_id=course.school_id,
                student_id=user.id,
                course_id=course.id,
                event_type="member_joined",
                source="user",
                occurred_at=now,
                evidence={"member_role": "student"},
            )
        )
        await db.commit()
    except IntegrityError:
        # 并发重复加入：整体回滚（含次数扣减），回读成员关系后幂等返回
        await db.rollback()
        course = await db.get(Course, invitation.course_id)
        if course is None:
            raise InvitationInvalidError("邀请码无效或已失效") from None
        return course, True

    return course, False


async def revoke_invitation(
    db: AsyncSession, *, course_id: str, invitation_id: str
) -> CourseInvitation | None:
    invitation = (
        await db.execute(
            select(CourseInvitation).where(
                CourseInvitation.id == invitation_id,
                CourseInvitation.course_id == course_id,
            )
        )
    ).scalar_one_or_none()
    if invitation is None:
        return None
    if invitation.status == "active":
        invitation.status = "revoked"
        await db.commit()
    return invitation


async def invitation_display_status(inv: CourseInvitation) -> str:
    return display_invitation_status(inv, utcnow())
