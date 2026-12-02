from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.db.base import Base
from app.models import (
    ClassroomParticipant,
    ClassroomSession,
    College,
    Course,
    CurriculumCourse,
    CurriculumVersion,
    Major,
    Presentation,
    School,
    Slide,
    StoredFile,
    User,
)
from app.security.passwords import hash_password
from app.services.classroom_context import build_classroom_context, render_context_block

pytestmark = pytest.mark.asyncio

PASSWORD = "Ctx#2026"
PPTX_MIME = (
    "application/vnd.openxmlformats-officedocument.presentationml.presentation"
)


def _seed(session) -> dict[str, str]:
    school = School(name="上下文测试大学", code="CTX-TEST")
    session.add(school)
    session.flush()
    college = College(school_id=school.id, name="经济学院")
    session.add(college)
    session.flush()
    major = Major(school_id=school.id, college_id=college.id, name="经济学")
    session.add(major)
    session.flush()
    teacher = User(
        school_id=school.id,
        major_id=major.id,
        email="t@ctx.test",
        password_hash=hash_password(PASSWORD),
        name="t",
        role="teacher",
        status="active",
    )
    session.add(teacher)
    session.flush()
    version = CurriculumVersion(
        school_id=school.id,
        major_id=major.id,
        version_code="2024",
        title="2024",
        status="published",
        created_by=teacher.id,
    )
    session.add(version)
    session.flush()
    cc = CurriculumCourse(
        curriculum_version_id=version.id,
        name="微观",
        category="discipline_basic",
        status="confirmed",
    )
    session.add(cc)
    session.flush()
    course = Course(
        school_id=school.id,
        major_id=major.id,
        curriculum_version_id=version.id,
        curriculum_course_id=cc.id,
        teacher_id=teacher.id,
        name="微观",
        term="2026-2027-1",
        class_name="班",
        status="active",
    )
    session.add(course)
    session.flush()
    stored = StoredFile(
        school_id=school.id,
        course_id=course.id,
        owner_id=teacher.id,
        purpose="presentation",
        original_name="a.pptx",
        storage_key="ctx/a.pptx",
        mime=PPTX_MIME,
        size_bytes=10,
        sha256="d" * 64,
        status="uploaded",
    )
    session.add(stored)
    session.flush()
    pres = Presentation(
        school_id=school.id,
        course_id=course.id,
        file_id=stored.id,
        title="课件",
        slide_count=3,
        status="ready",
        render_status="done",
        uploaded_by=teacher.id,
    )
    session.add(pres)
    session.flush()
    session.add_all(
        [
            Slide(
                presentation_id=pres.id,
                slide_index=1,
                title="需求",
                text_content="需求定律：价格上升需求量下降。",
            ),
            Slide(
                presentation_id=pres.id,
                slide_index=2,
                title="供给",
                text_content="供给曲线：成本变化影响供给。",
            ),
            Slide(
                presentation_id=pres.id,
                slide_index=3,
                title="均衡与弹性",
                text_content="市场均衡与需求价格弹性的关系。",
            ),
        ]
    )
    session.flush()
    cs = ClassroomSession(
        school_id=school.id,
        course_id=course.id,
        teacher_id=teacher.id,
        presentation_id=pres.id,
        title="第一节",
        invite_code="CTXTEST0001",
        status="active",
        current_slide_index=2,
    )
    session.add(cs)
    session.commit()
    return {"session_id": cs.id, "presentation_id": pres.id}


@pytest.fixture
def env(tmp_path: Path) -> Iterator[dict]:
    path = tmp_path / "ctx.db"
    sync_engine = create_engine(f"sqlite:///{path}")

    @event.listens_for(sync_engine, "connect")
    def _fk(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(sync_engine)
    with sessionmaker(bind=sync_engine, expire_on_commit=False)() as session:
        ids = _seed(session)
    sync_engine.dispose()

    engine = create_async_engine(f"sqlite+aiosqlite:///{path}")
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    yield {**ids, "factory": factory}
    import asyncio

    asyncio.run(engine.dispose())


async def test_build_context_includes_current_and_retrieval(env: dict) -> None:
    async with env["factory"]() as db:
        ctx = await build_classroom_context(db, env["session_id"], "弹性")
    assert ctx is not None
    assert ctx.current_slide_index == 2
    assert ctx.current_slide is not None
    assert ctx.current_slide["slide_index"] == 2
    assert 3 in ctx.available_pages and 2 in ctx.available_pages
    assert any(h["slide_index"] == 3 for h in ctx.retrieval)
    block = render_context_block(ctx)
    assert "第 2 页" in block
    assert "[p3]" in block
    assert "使用规则" in block
    assert json.dumps(ctx.to_dict(), ensure_ascii=False)  # 可序列化


async def test_build_context_no_match_only_current(env: dict) -> None:
    async with env["factory"]() as db:
        ctx = await build_classroom_context(db, env["session_id"], "量子物理")
    assert ctx is not None
    assert ctx.retrieval == []
    assert ctx.available_pages == [2]
    assert "（无）" in render_context_block(ctx)


async def _add_student(db: AsyncSession, session_id: str, page: int | None) -> str:
    session = await db.get(ClassroomSession, session_id)
    assert session is not None
    student = User(
        school_id=session.school_id,
        email=f"s{page}@ctx.test",
        password_hash=hash_password(PASSWORD),
        name="s",
        role="student",
        status="active",
    )
    db.add(student)
    await db.flush()
    db.add(
        ClassroomParticipant(
            classroom_session_id=session.id,
            user_id=student.id,
            role="student",
            current_slide_index=page,
        )
    )
    await db.commit()
    return student.id


async def test_independent_mode_uses_student_own_page(env: dict) -> None:
    async with env["factory"]() as db:
        session = await db.get(ClassroomSession, env["session_id"])
        assert session is not None
        session.navigation_mode = "independent"
        await db.commit()
        student_id = await _add_student(db, session.id, 3)

        ctx = await build_classroom_context(db, session.id, "弹性", viewer_user_id=student_id)
        assert ctx is not None
        assert ctx.current_slide_index == 3
        assert ctx.context_scope == "student"
        assert ctx.current_slide is not None
        assert ctx.current_slide["slide_index"] == 3
        block = render_context_block(ctx)
        assert "学生个人阅读页" in block
        assert "自由翻页" in block
        assert "使用规则" in block

        # 教师（无 viewer）仍使用课堂共享页
        teacher_ctx = await build_classroom_context(db, session.id, "弹性")
        assert teacher_ctx is not None
        assert teacher_ctx.current_slide_index == 2
        assert teacher_ctx.context_scope == "classroom"


async def test_synchronized_mode_ignores_personal_page(env: dict) -> None:
    async with env["factory"]() as db:
        student_id = await _add_student(db, env["session_id"], 3)
        ctx = await build_classroom_context(
            db, env["session_id"], "弹性", viewer_user_id=student_id
        )
    assert ctx is not None
    assert ctx.navigation_mode == "synchronized"
    assert ctx.current_slide_index == 2
    assert ctx.context_scope == "classroom"


async def test_independent_mode_falls_back_without_personal_page(env: dict) -> None:
    async with env["factory"]() as db:
        session = await db.get(ClassroomSession, env["session_id"])
        assert session is not None
        session.navigation_mode = "independent"
        await db.commit()
        student_id = await _add_student(db, session.id, None)
        ctx = await build_classroom_context(
            db, session.id, "弹性", viewer_user_id=student_id
        )
    assert ctx is not None
    assert ctx.current_slide_index == 2
    assert ctx.context_scope == "classroom"


async def test_build_context_missing_session(env: dict) -> None:
    async with env["factory"]() as db:
        assert await build_classroom_context(db, "nonexistent-id", "弹性") is None
