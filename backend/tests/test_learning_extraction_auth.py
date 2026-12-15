"""P0 回归：证据提取/状态重算端点的课程归属与成员校验。

缺陷背景（测试报告 P0-1）：修复前 trigger_extraction / refresh_states 仅校验 TEACHER
角色，任意教师可对他课学生触发写入（实测 HTTP 200）。本测试锁定该越权路径。
"""

from __future__ import annotations

import asyncio
import uuid
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.models  # noqa: F401
from app.db.base import Base
from app.models import College, Course, CourseMember, Major, School, User
from app.security.passwords import hash_password
from app.security.roles import STUDENT, TEACHER
from app.api.routes.learning_extraction import _require_course_teacher
from app.learning_extraction.task_runner import ExtractionTaskRunner


@pytest.fixture()
def maker():
    async def _run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        m = async_sessionmaker(engine, expire_on_commit=False)
        async with m() as session:
            yield session, m
        await engine.dispose()

    return _run


def _uid() -> str:
    return str(uuid.uuid4())


async def _seed(session):
    school = School(name="鉴权校", code="AU-" + _uid()[:6])
    session.add(school)
    await session.flush()
    college = College(school_id=school.id, name="学院")
    session.add(college)
    await session.flush()
    major = Major(school_id=school.id, college_id=college.id, name="专业", duration_years=4)
    session.add(major)
    await session.flush()
    pwd = hash_password("Test@12345")

    def user(role, prefix):
        u = User(school_id=school.id, email=f"{prefix}_{_uid()[:6]}@x.com",
                 password_hash=pwd, name=prefix, role=role, status="active")
        session.add(u)
        return u

    owner = user(TEACHER, "owner")
    other = user(TEACHER, "other")
    student = user(STUDENT, "stu")
    outsider = user(STUDENT, "out")
    await session.flush()
    course = Course(school_id=school.id, teacher_id=owner.id, name="课程", term="2026-1", status="active")
    session.add(course)
    await session.flush()
    session.add(CourseMember(course_id=course.id, user_id=student.id, member_role=STUDENT))
    await session.commit()
    return dict(school=school, owner=owner, other=other, student=student,
                outsider=outsider, course=course)


def _ctx(user):
    return SimpleNamespace(user=user)


@pytest.mark.asyncio
async def test_owner_teacher_allowed(maker):
    async for session, _ in maker():
        d = await _seed(session)
        await _require_course_teacher(session, actor=_ctx(d["owner"]),
                                      course_id=d["course"].id, student_id=d["student"].id)


@pytest.mark.asyncio
async def test_non_owner_teacher_rejected(maker):
    async for session, _ in maker():
        d = await _seed(session)
        with pytest.raises(HTTPException) as ex:
            await _require_course_teacher(session, actor=_ctx(d["other"]),
                                          course_id=d["course"].id, student_id=d["student"].id)
        assert ex.value.status_code == 403


@pytest.mark.asyncio
async def test_owner_but_student_not_member_rejected(maker):
    async for session, _ in maker():
        d = await _seed(session)
        with pytest.raises(HTTPException) as ex:
            await _require_course_teacher(session, actor=_ctx(d["owner"]),
                                          course_id=d["course"].id, student_id=d["outsider"].id)
        assert ex.value.status_code == 403


@pytest.mark.asyncio
async def test_admin_allowed(maker):
    async for session, _ in maker():
        d = await _seed(session)
        admin = User(school_id=d["school"].id, email=f"admin_{_uid()[:6]}@x.com",
                     password_hash=hash_password("Test@12345"), name="admin",
                     role="platform_admin", status="active")
        session.add(admin)
        await session.flush()
        await _require_course_teacher(session, actor=_ctx(admin),
                                      course_id=d["course"].id, student_id=d["student"].id)


@pytest.mark.asyncio
async def test_task_runner_owner_tracking():
    runner = ExtractionTaskRunner.__new__(ExtractionTaskRunner)
    runner._tasks = {}
    runner._handles = {}
    tid = runner.submit(lambda s: asyncio.sleep(0, result={}), owner_id="teacher-1")
    assert runner.owner_of(tid) == "teacher-1"
    assert runner.owner_of("missing") is None
    await asyncio.sleep(0)
