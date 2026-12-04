from __future__ import annotations

import asyncio
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app import services
from app.db.base import Base
from app.models import (
    ClassroomSession,
    College,
    Conversation,
    ConversationParticipant,
    Course,
    CurriculumCourse,
    CurriculumVersion,
    Major,
    Message,
    Presentation,
    School,
    Slide,
    StoredFile,
    TaskExecution,
    User,
)
from app.security.passwords import hash_password
from app.services import classroom_service, task_service

pytestmark = pytest.mark.asyncio

PASSWORD = "Wire#2026"
PPTX_MIME = (
    "application/vnd.openxmlformats-officedocument.presentationml.presentation"
)


def _seed(session) -> dict[str, str]:
    school = School(name="连线测试大学", code="WIRE-TEST")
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
        email="t@wire.test",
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
        storage_key="wire/a.pptx",
        mime=PPTX_MIME,
        size_bytes=10,
        sha256="e" * 64,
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
                text_content="需求定律。",
            ),
            Slide(
                presentation_id=pres.id,
                slide_index=2,
                title="供给",
                text_content="供给曲线。",
            ),
            Slide(
                presentation_id=pres.id,
                slide_index=3,
                title="弹性",
                text_content="需求价格弹性。",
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
        invite_code="WIRETEST001",
        status="active",
        current_slide_index=2,
    )
    session.add(cs)
    session.commit()
    return {"session_id": cs.id, "course_id": course.id}


@pytest.fixture
def env(tmp_path: Path) -> Iterator[dict]:
    path = tmp_path / "wire.db"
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
    asyncio.run(engine.dispose())


async def test_session_conversation_lazy_create_and_idempotent(env: dict) -> None:
    factory = env["factory"]
    async with factory() as db:
        session = await db.get(ClassroomSession, env["session_id"])
        first = await classroom_service.get_or_create_session_conversation(db, session)
        second = await classroom_service.get_or_create_session_conversation(db, session)

    assert first.id == second.id
    assert first.classroom_session_id == env["session_id"]
    assert sorted(first.selected_agent_ids) == ["alex", "ethan", "mia"]
    async with factory() as db:
        rows = (
            await db.execute(
                select(ConversationParticipant).where(
                    ConversationParticipant.conversation_id == first.id
                )
            )
        ).scalars().all()
        assert sorted(r.agent_id for r in rows) == ["alex", "ethan", "mia"]
        refreshed = await db.get(ClassroomSession, env["session_id"])
        assert refreshed.conversation_id == first.id


async def test_run_task_persists_snapshot_and_wires_runner(
    env: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = env["factory"]
    # 预创建绑定会话的对话、用户消息与任务
    async with factory() as db:
        session = await db.get(ClassroomSession, env["session_id"])
        conv = await classroom_service.get_or_create_session_conversation(db, session)
        user_msg = Message(
            conversation_id=conv.id,
            task_id=None,
            sender_type="user",
            message_type="message",
            content="什么是需求价格弹性",
        )
        db.add(user_msg)
        await db.flush()
        task = TaskExecution(
            conversation_id=conv.id,
            user_message_id=user_msg.id,
            participating_agent_ids=["alex", "mia", "ethan"],
            status="queued",
        )
        db.add(task)
        await db.commit()
        task_id = task.id

    captured: dict = {}

    class _FakeBroker:
        async def emit(self, event_type, **kwargs):
            return None

    async def _fake_multi(*args, **kwargs):
        captured.update(kwargs)
        return None

    monkeypatch.setattr(task_service, "SessionLocal", factory)
    monkeypatch.setattr(services.task_service, "event_broker", _FakeBroker())
    monkeypatch.setattr(task_service, "event_broker", _FakeBroker())
    monkeypatch.setattr(task_service, "_run_multi_task", _fake_multi)

    await task_service.run_task(task_id)

    # 快照落库
    async with factory() as db:
        task = await db.get(TaskExecution, task_id)
        assert task.classroom_context is not None
        assert task.classroom_context["session_id"] == env["session_id"]
        assert task.classroom_context["current_slide_index"] == 2
        # 检索命中相关页，available_pages 至少包含当前页(2)与弹性页(3)
        assert {2, 3}.issubset(set(task.classroom_context["available_pages"]))
        # 教学计划与上下文一并落库，供恢复与审计复用
        assert task.teaching_plan is not None
        assert task.teaching_plan["problem_type"] == "concept_explanation"
        assert task.teaching_plan["agents"]
        saved_plan_id = task.teaching_plan["plan_id"]

    # 上下文注入到 runner
    block = captured.get("classroom_context_block")
    assert block is not None and "【课堂课件上下文】" in block
    pages = captured.get("classroom_available_pages")
    assert {2, 3}.issubset(set(pages))
    assert captured.get("teaching_plan") is not None
    assert captured["teaching_plan"]["plan_id"] == saved_plan_id
