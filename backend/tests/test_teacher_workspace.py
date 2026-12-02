﻿﻿﻿﻿﻿"""Round 10：教师工作空间、课程设计讨论与教师模式上下文测试。

覆盖：
- 首页聚合的课程/最近课堂/最近课件/待办/学情摘要与数据库真实行一致；
- 教师只能看到自己的课程，学生与管理员不可访问教师接口；
- 课程设计讨论 1–3 Agent 约束、课程归属校验与创建者私有访问；
- 设计讨论任务注入真实课程上下文与教师模式约束，且不做课件引用门控。
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.api.deps import get_session as original_get_session
from app.db.base import Base
from app.main import app
from app.models import (
    Agent,
    Assessment,
    AssessmentResult,
    ClassroomParticipant,
    ClassroomSession,
    College,
    Conversation,
    Course,
    CourseMember,
    CurriculumCourse,
    CurriculumVersion,
    LearningEvent,
    Major,
    Message,
    Presentation,
    School,
    StoredFile,
    TaskExecution,
    User,
)
from app.security.passwords import hash_password
from app.security.timeutil import utcnow
from app.services import task_service

PASSWORD = "Teacher#2026"
PPTX_MIME = (
    "application/vnd.openxmlformats-officedocument.presentationml.presentation"
)


def _seed(session) -> dict[str, str]:
    school = School(name="教师空间测试大学", code="TEACHER-SPACE-TEST")
    session.add(school)
    session.flush()
    college = College(school_id=school.id, name="经济学院")
    session.add(college)
    session.flush()
    major = Major(school_id=school.id, college_id=college.id, name="经济学（教师）")
    session.add(major)
    session.flush()

    password_hash = hash_password(PASSWORD)

    for agent_id, name, role in (
        ("alex", "Alex", "teacher"),
        ("mia", "Mia", "assistant"),
        ("ethan", "Ethan", "student"),
    ):
        session.add(
            Agent(
                id=agent_id,
                name=name,
                role=role,
                avatar_url="",
                theme_color="#4f46e5",
                short_description="",
            )
        )
    session.flush()

    def user(email: str, role: str) -> User:
        row = User(
            school_id=school.id,
            major_id=major.id,
            email=email,
            password_hash=password_hash,
            name=email.split("@")[0],
            role=role,
            status="active",
        )
        session.add(row)
        session.flush()
        return row

    admin = user("admin@teacher.test", "platform_admin")
    teacher = user("teacher@teacher.test", "teacher")
    other_teacher = user("other@teacher.test", "teacher")
    student1 = user("student1@teacher.test", "student")
    student2 = user("student2@teacher.test", "student")

    version = CurriculumVersion(
        school_id=school.id,
        major_id=major.id,
        version_code="2024",
        title="2024 版培养方案",
        status="published",
        created_by=admin.id,
    )
    session.add(version)
    session.flush()
    curriculum_course = CurriculumCourse(
        curriculum_version_id=version.id,
        name="微观经济学",
        category="discipline_basic",
        credits=3,
        total_hours=48,
        suggested_term="1",
        status="confirmed",
    )
    session.add(curriculum_course)
    session.flush()

    course = Course(
        school_id=school.id,
        major_id=major.id,
        curriculum_version_id=version.id,
        curriculum_course_id=curriculum_course.id,
        teacher_id=teacher.id,
        name="微观经济学",
        term="2026-2027-1",
        class_name="智能商务 1 班",
        status="active",
    )
    session.add(course)
    session.flush()
    session.add_all(
        [
            CourseMember(course_id=course.id, user_id=student1.id),
            CourseMember(course_id=course.id, user_id=student2.id),
        ]
    )

    stored = StoredFile(
        school_id=school.id,
        course_id=course.id,
        owner_id=teacher.id,
        purpose="presentation",
        original_name="第一讲.pptx",
        storage_key=f"teacher/{course.id}.pptx",
        mime=PPTX_MIME,
        size_bytes=2048,
        sha256="f" * 64,
        status="uploaded",
    )
    session.add(stored)
    session.flush()
    presentation = Presentation(
        school_id=school.id,
        course_id=course.id,
        file_id=stored.id,
        title="第一讲 需求与供给",
        slide_count=3,
        status="ready",
        render_status="ready",
        uploaded_by=teacher.id,
    )
    session.add(presentation)
    session.flush()

    classroom = ClassroomSession(
        school_id=school.id,
        course_id=course.id,
        teacher_id=teacher.id,
        presentation_id=presentation.id,
        title="需求与供给 · 实时课堂",
        invite_code="TEACHERSPACE1",
        status="active",
        current_slide_index=1,
        started_at=utcnow(),
    )
    session.add(classroom)
    session.flush()
    session.add(
        ClassroomParticipant(
            classroom_session_id=classroom.id,
            user_id=teacher.id,
            role="teacher",
            joined_at=utcnow(),
            last_seen_at=utcnow(),
        )
    )

    assessment = Assessment(
        course_id=course.id,
        type="quiz",
        title="阶段测验一",
        total_score=100,
        status="published",
        published_at=utcnow(),
        created_by=teacher.id,
        settings={},
    )
    session.add(assessment)
    session.flush()
    session.add(
        AssessmentResult(
            assessment_id=assessment.id,
            student_id=student1.id,
            score=60,
            max_score=100,
            submitted_at=utcnow(),
            detail={},
        )
    )

    session.add_all(
        [
            LearningEvent(
                school_id=school.id,
                student_id=student1.id,
                course_id=course.id,
                event_type="question",
                source="system",
                occurred_at=utcnow(),
                evidence={"preview": "什么是需求价格弹性"},
            ),
            LearningEvent(
                school_id=school.id,
                student_id=student2.id,
                course_id=course.id,
                event_type="member_joined",
                source="system",
                occurred_at=utcnow(),
                evidence={},
            ),
        ]
    )
    chat_conversation = Conversation(
        title="课程问答",
        selected_agent_ids=["mia"],
        course_id=course.id,
        created_by=student1.id,
    )
    session.add(chat_conversation)
    session.commit()

    return {
        "school_id": school.id,
        "course_id": course.id,
        "presentation_id": presentation.id,
        "classroom_id": classroom.id,
        "assessment_id": assessment.id,
        "admin_id": admin.id,
        "teacher_id": teacher.id,
        "other_teacher_id": other_teacher.id,
        "student1_id": student1.id,
        "student2_id": student2.id,
        "chat_conversation_id": chat_conversation.id,
    }


@pytest.fixture()
def env(tmp_path: Path, monkeypatch) -> Iterator[dict[str, Any]]:
    from app.agents.registry import registry

    if not registry.is_loaded():
        registry.load()
    path = tmp_path / "teacher.db"
    sync_engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(sync_engine)
    factory = sessionmaker(bind=sync_engine, expire_on_commit=False)
    with factory() as session:
        ids = _seed(session)
    sync_engine.dispose()

    engine = create_async_engine(
        f"sqlite+aiosqlite:///{path}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine.sync_engine, "connect")
    def _fk(connection, _record):  # pragma: no cover
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    session_factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)

    async def override():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[original_get_session] = override
    monkeypatch.setattr("app.services.task_service.SessionLocal", session_factory)
    client = TestClient(app)
    try:
        yield {
            "client": client,
            "session_factory": session_factory,
            "engine": engine,
            **ids,
        }
    finally:
        app.dependency_overrides.clear()
        asyncio.run(engine.dispose())


def _login(client: TestClient, email: str) -> None:
    response = client.post(
        "/api/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text


def _run(coro):
    return asyncio.run(coro)


def _count(env: dict[str, Any], statement) -> int:
    async def _inner() -> int:
        async with env["session_factory"]() as session:
            return int((await session.execute(statement)).scalar_one())

    return _run(_inner())


def test_workspace_aggregates_real_rows_and_scopes_teacher(env) -> None:
    client = env["client"]
    _login(client, "teacher@teacher.test")
    response = client.get("/api/teacher/workspace?days=30")
    assert response.status_code == 200, response.text
    data = response.json()

    course = data["courses"][0]
    assert course["id"] == env["course_id"]
    assert course["member_count"] == 2
    assert course["presentation_count"] == 1
    assert course["design_discussion_count"] == 0

    assert len(data["recent_sessions"]) == 1
    session = data["recent_sessions"][0]
    assert session["id"] == env["classroom_id"]
    assert session["presentation_title"] == "第一讲 需求与供给"
    assert session["participant_count"] == 1

    assert len(data["recent_presentations"]) == 1
    assert data["recent_presentations"][0]["slide_count"] == 3

    kinds = {item["kind"] for item in data["todos"]}
    assert {"active_session", "assessment_pending"} <= kinds

    # 学情摘要与原始行一致
    expected_events = _count(
        env,
        select(func.count(LearningEvent.id)).where(
            LearningEvent.course_id == env["course_id"]
        ),
    )
    summary = data["learning"]["course_summaries"][0]
    assert summary["total_events"] == expected_events == 2
    assert summary["active_student_count"] == 2
    assert summary["avg_assessment_ratio"] == 0.6
    assert summary["data_insufficient"] is False
    assert data["learning"]["totals"]["total_events"] == expected_events
    assert data["learning"]["totals"]["submitted_count"] == 1

    # 其他教师看不到本课程
    client.post("/api/auth/logout")
    _login(client, "other@teacher.test")
    other = client.get("/api/teacher/workspace").json()
    assert other["courses"] == []
    assert other["recent_sessions"] == []
    assert other["todos"] == []
    assert other["learning"]["data_insufficient"] is True

    # 学生不可访问教师接口
    client.post("/api/auth/logout")
    _login(client, "student1@teacher.test")
    assert client.get("/api/teacher/workspace").status_code == 403


def test_design_discussion_crud_limits_and_ownership(env) -> None:
    client = env["client"]
    _login(client, "teacher@teacher.test")

    created = client.post(
        "/api/teacher/design-discussions",
        json={
            "course_id": env["course_id"],
            "title": "第三周课程设计",
            "agent_ids": ["mia"],
        },
    )
    assert created.status_code == 201, created.text
    first = created.json()
    assert first["course_id"] == env["course_id"]
    assert first["agents"][0]["id"] == "mia"

    triple = client.post(
        "/api/teacher/design-discussions",
        json={
            "course_id": env["course_id"],
            "agent_ids": ["alex", "mia", "ethan"],
        },
    )
    assert triple.status_code == 201, triple.text
    assert triple.json()["selected_agent_ids"] == ["alex", "mia", "ethan"]

    too_many = client.post(
        "/api/teacher/design-discussions",
        json={
            "course_id": env["course_id"],
            "agent_ids": ["alex", "mia", "ethan", "mia"],
        },
    )
    assert too_many.status_code == 422

    unknown = client.post(
        "/api/teacher/design-discussions",
        json={"course_id": env["course_id"], "agent_ids": ["nobody"]},
    )
    assert unknown.status_code == 400

    listed = client.get(
        f"/api/teacher/design-discussions?course_id={env['course_id']}"
    )
    assert listed.status_code == 200
    assert listed.json()["count"] == 2

    # 其他教师既不能按我的课程筛选，也看不到我的设计讨论
    client.post("/api/auth/logout")
    _login(client, "other@teacher.test")
    assert (
        client.get(
            f"/api/teacher/design-discussions?course_id={env['course_id']}"
        ).status_code
        == 403
    )
    assert client.get("/api/teacher/design-discussions").json()["count"] == 0
    assert (
        client.get(f"/api/teacher/design-discussions/{first['id']}").status_code
        == 404
    )
    assert (
        client.delete(f"/api/teacher/design-discussions/{first['id']}").status_code
        == 404
    )
    assert (
        client.post(
            "/api/teacher/design-discussions",
            json={"course_id": env["course_id"], "agent_ids": ["mia"]},
        ).status_code
        == 403
    )

    client.post("/api/auth/logout")
    _login(client, "teacher@teacher.test")
    deleted = client.delete(f"/api/teacher/design-discussions/{first['id']}")
    assert deleted.status_code == 200
    assert client.get("/api/teacher/design-discussions").json()["count"] == 1

    # 学生不能创建
    client.post("/api/auth/logout")
    _login(client, "student1@teacher.test")
    assert (
        client.post(
            "/api/teacher/design-discussions",
            json={"course_id": env["course_id"], "agent_ids": ["mia"]},
        ).status_code
        == 403
    )


def test_design_conversation_is_private_to_creator(env) -> None:
    client = env["client"]
    _login(client, "teacher@teacher.test")
    created = client.post(
        "/api/teacher/design-discussions",
        json={"course_id": env["course_id"], "agent_ids": ["mia"]},
    )
    conversation_id = created.json()["id"]

    detail = client.get(f"/api/conversations/{conversation_id}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["conversation"]["selected_agent_ids"] == ["mia"]

    listed = client.get("/api/conversations").json()
    assert any(item["id"] == conversation_id for item in listed)

    client.post("/api/auth/logout")
    # 未登录：列表不可见，详情/消息被拒绝
    anonymous_list = client.get("/api/conversations").json()
    assert all(item["id"] != conversation_id for item in anonymous_list)
    assert client.get(f"/api/conversations/{conversation_id}").status_code == 403
    assert (
        client.get(f"/api/conversations/{conversation_id}/messages").status_code
        == 403
    )

    # 其他教师同样被拒绝
    _login(client, "other@teacher.test")
    assert client.get(f"/api/conversations/{conversation_id}").status_code == 403
    assert (
        client.patch(
            f"/api/conversations/{conversation_id}",
            json={"selected_agent_ids": ["mia", "alex"]},
        ).status_code
        == 403
    )


async def _create_design_task(env: dict[str, Any]) -> tuple[str, str]:
    async with env["session_factory"]() as db:
        conversation = Conversation(
            title="课程设计讨论",
            selected_agent_ids=["alex", "mia", "ethan"],
            course_id=env["course_id"],
            created_by=env["teacher_id"],
            purpose="design",
        )
        db.add(conversation)
        await db.flush()
        user_message = Message(
            conversation_id=conversation.id,
            sender_type="user",
            message_type="question",
            content="这门课的难点在哪里？请结合课件和学情给出设计建议。",
        )
        db.add(user_message)
        await db.flush()
        task = TaskExecution(
            conversation_id=conversation.id,
            user_message_id=user_message.id,
            participating_agent_ids=["alex", "mia", "ethan"],
            status="queued",
        )
        db.add(task)
        await db.commit()
        return conversation.id, task.id


@pytest.mark.asyncio
async def test_design_task_injects_course_context_without_citation_gate(
    env, monkeypatch: pytest.MonkeyPatch
) -> None:
    conversation_id, task_id = await _create_design_task(env)
    captured: dict[str, Any] = {}

    class _FakeBroker:
        async def emit(self, event_type, **kwargs):
            return None

    async def _fake_multi(*args, **kwargs):
        captured.update(kwargs)
        return None

    monkeypatch.setattr(task_service, "event_broker", _FakeBroker())
    monkeypatch.setattr(task_service, "_run_multi_task", _fake_multi)

    await task_service.run_task(task_id)

    block = captured.get("classroom_context_block")
    assert block is not None
    assert "【课程设计上下文】" in block
    assert "教师模式" in block
    assert "微观经济学" in block
    assert "已上传课件" in block
    assert "第一讲 需求与供给" in block
    assert "学情摘要" in block
    assert "已录入 1/2 人" in block
    # 课程设计讨论不做课件页码门控
    assert captured.get("classroom_available_pages") is None

    async with env["session_factory"]() as db:
        conversation = await db.get(Conversation, conversation_id)
        assert conversation is not None and conversation.purpose == "design"


def test_free_discussion_topic_and_mine_filter(env: dict[str, Any]) -> None:
    """自由讨论：主题写入会话，mine 过滤只返回本人发起的会话。"""
    client = env["client"]
    _login(client, "teacher@teacher.test")
    created = client.post(
        "/api/conversations",
        json={
            "title": "需求弹性课堂外讨论",
            "selected_agent_ids": ["alex"],
            "course_id": env["course_id"],
            "topic": "课程知识讨论",
        },
    )
    assert created.status_code == 201, created.text
    conversation = created.json()
    assert conversation["topic"] == "课程知识讨论"
    assert conversation["purpose"] == "chat"
    assert conversation["classroom_session_id"] is None

    mine = client.get("/api/conversations?mine=true")
    assert mine.status_code == 200
    assert conversation["id"] in [item["id"] for item in mine.json()]

    detail = client.get(f"/api/conversations/{conversation['id']}")
    assert detail.status_code == 200
    assert detail.json()["conversation"]["topic"] == "课程知识讨论"

    student = TestClient(app)
    try:
        _login(student, "student1@teacher.test")
        student_mine = student.get("/api/conversations?mine=true")
        assert student_mine.status_code == 200
        assert conversation["id"] not in [item["id"] for item in student_mine.json()]
    finally:
        student.close()
