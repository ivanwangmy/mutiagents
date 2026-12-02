from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import School, User
from app.security.passwords import hash_password
from app.security.roles import STUDENT

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_email(value: str) -> str:
    return value.strip().lower()


def email_problem(value: str) -> str | None:
    email = normalize_email(value)
    if len(email) > 160:
        return "邮箱长度不能超过 160 个字符"
    if not EMAIL_RE.match(email):
        return "邮箱格式不正确"
    return None


async def resolve_default_school(db: AsyncSession) -> School:
    """注册/初始化使用的默认学校：优先 code，其次第一个启用学校，最后按配置创建。"""
    code = settings.default_school_code.strip()
    if code:
        row = (
            await db.execute(
                select(School).where(School.code == code, School.status == "active")
            )
        ).scalar_one_or_none()
        if row is not None:
            return row

    row = (
        await db.execute(
            select(School).where(School.status == "active").order_by(School.created_at)
        )
    ).scalars().first()
    if row is not None:
        return row

    school = School(name=settings.default_school_name, status="active")
    db.add(school)
    await db.flush()
    return school


async def create_user(
    db: AsyncSession,
    *,
    email: str,
    password: str,
    name: str,
    role: str = STUDENT,
    school_id: str | None = None,
    student_no: str | None = None,
    employee_no: str | None = None,
    major_id: str | None = None,
    must_change_password: bool = False,
) -> User:
    normalized = normalize_email(email)
    existing = (
        await db.execute(select(User).where(User.email == normalized))
    ).scalar_one_or_none()
    if existing is not None:
        raise ValueError("该邮箱已被注册")

    if school_id is None:
        school_id = (await resolve_default_school(db)).id

    user = User(
        school_id=school_id,
        email=normalized,
        password_hash=hash_password(password),
        name=name.strip(),
        role=role,
        student_no=(student_no or None),
        employee_no=(employee_no or None),
        major_id=major_id or None,
        status="active",
        must_change_password=must_change_password,
    )
    db.add(user)
    await db.flush()
    return user
