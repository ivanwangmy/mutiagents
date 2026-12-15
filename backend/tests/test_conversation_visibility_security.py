"""上线前安全整改：会话可见性服务端鉴权测试（fail-closed）。

覆盖 8 类必需场景：
1. 未登录不得仅凭会话 ID 读取任何会话；
2. 学生可访问本人的私人讨论；
3. 学生不得访问他人的私人讨论；
4. 教师不得访问学生的私人讨论（角色不自动授权）；
5. 学生可访问本人有权限的课程公共讨论；
   6. 学生不得访问未加入课程的公共讨论；
7. 教师可访问本人负责课程的公共讨论；
8. 教师不得访问非本人负责课程的公共讨论；
另含历史 visibility=NULL 的 fail-closed 专项验证与列表端点过滤验证。

全部使用 SQLite 内存/文件夹具，不依赖外部 PostgreSQL，不打真实模型 API。
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.api.deps import get_session as original_get_session
from app.db.base import Base
from app.main import app
from app.models import (
    Agent,
    College,
    Conversation,
    Course,
    CourseMember,
    Major,
    School,
    User,
)
from app.security.passwords import hash_password

PASSWORD = "Security#2026"


def _seed(session) -> dict[str, Any]:
    school = School(name="可见性安全测试大学", code="VIS-SEC-TEST")
    session.add(school)
    session.flush()
    college = College(school_id=school.id, name="经济学院")
    session.add(college)
    session.flush()
    major = Major(
        school_id=school.id, college_id=college.id, name="经济学", duration_years=4
    )
    session.add(major)
    session.flush()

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

    pwd = hash_password(PASSWORD)

    def user(email: str, role: str) -> User:
        row = User(
            school_id=school.id,
            major_id=major.id,
            email=email,
            password_hash=pwd,
            name=email.split("@")[0],
            role=role,
            status="active",
        )
        session.add(row)
        session.flush()
        return row

    teacher = user("teacher@vis.test", "teacher")
    other_teacher = user("otherteacher@vis.test", "teacher")
    student_a = user("studenta@vis.test", "student")
    student_b = user("studentb@vis.test", "student")
    outsider = user("outsider@vis.test", "student")

    def course(teacher_id: str, term: str) -> Course:
        row = Course(
            school_id=school.id,
            teacher_id=teacher_id,
            name="可见性课程",
            term=term,
            status="active",
        )
        session.add(row)
        session.flush()
        return row

    course_a = course(teacher.id, "2026-1")
    course_b = course(other_teacher.id, "2026-2")
    session.add_all(
        [
            CourseMember(course_id=course_a.id, user_id=student_a.id),
            CourseMember(course_id=course_a.id, user_id=student_b.id),
        ]
    )
    session.flush()

    def conv(title: str, created_by: str, visibility: str | None, course_id: str | None = None) -> Conversation:
        row = Conversation(
            title=title,
            selected_agent_ids=["alex"],
            purpose="chat",
            created_by=created_by,
            visibility=visibility,
            course_id=course_id,
        )
        session.add(row)
        session.flush()
        return row

    student_a_private = conv("学生A私人讨论", student_a.id, "private")
    student_b_private = conv("学生B私人讨论", student_b.id, "private")
    course_public = conv("课程公共讨论", teacher.id, "course", course_a.id)
    course_public_by_student = conv("学生发起的课程公共讨论", student_a.id, "course", course_a.id)
    other_course_public = conv("其他教师课程讨论", other_teacher.id, "course", course_b.id)
    legacy_null = conv("历史NULL会话", student_a.id, None, course_a.id)
    legacy_null_plain = conv("历史NULL通用会话", student_a.id, None)

    session.commit()
    return {
        "teacher_id": teacher.id,
        "other_teacher_id": other_teacher.id,
        "student_a_id": student_a.id,
        "student_b_id": student_b.id,
        "outsider_id": outsider.id,
        "course_a_id": course_a.id,
        "course_b_id": course_b.id,
        "student_a_private": student_a_private.id,
        "student_b_private": student_b_private.id,
        "course_public": course_public.id,
        "course_public_by_student": course_public_by_student.id,
        "other_course_public": other_course_public.id,
        "legacy_null": legacy_null.id,
        "legacy_null_plain": legacy_null_plain.id,
    }


@pytest.fixture()
def env(tmp_path: Path) -> Iterator[dict[str, Any]]:
    path = tmp_path / "vis.db"
    sync_engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(sync_engine)
    with sessionmaker(bind=sync_engine, expire_on_commit=False)() as session:
        ids = _seed(session)
    sync_engine.dispose()

    engine = create_async_engine(
        f"sqlite+aiosqlite:///{path}",
        connect_args={"check_same_thread": False},
    )
    session_factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)

    async def override():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[original_get_session] = override
    client = TestClient(app)
    try:
        yield {"client": client, **ids}
    finally:
        client.close()
        app.dependency_overrides.clear()
        asyncio.run(engine.dispose())


def _login(client: TestClient, email: str) -> None:
    r = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text


def _get(client: TestClient, conversation_id: str) -> int:
    return client.get(f"/api/conversations/{conversation_id}").status_code


# ---- 1. 未登录不得仅凭 ID 访问 -------------------------------------------


def test_anonymous_cannot_read_any_conversation_by_id(env):
    client = env["client"]
    assert _get(client, env["student_a_private"]) == 401
    assert _get(client, env["course_public"]) == 401
    assert _get(client, env["legacy_null"]) == 401
    assert client.get(f"/api/conversations/{env['course_public']}/messages").status_code == 401


# ---- 2/3. 学生私人讨论：本人可见，他人不可见 -----------------------------


def test_student_can_read_own_private(env):
    client = env["client"]
    _login(client, "studenta@vis.test")
    assert _get(client, env["student_a_private"]) == 200


def test_student_cannot_read_others_private(env):
    client = env["client"]
    _login(client, "studentb@vis.test")
    assert _get(client, env["student_a_private"]) == 403
    assert client.get(f"/api/conversations/{env['student_a_private']}/messages").status_code == 403


# ---- 4. 教师不得访问学生私人讨论 -----------------------------------------


def test_teacher_cannot_read_student_private(env):
    client = env["client"]
    _login(client, "teacher@vis.test")
    assert _get(client, env["student_a_private"]) == 403
    assert _get(client, env["legacy_null_plain"]) == 403


# ---- 5/6. 学生与课程公共讨论 ---------------------------------------------


def test_student_can_read_enrolled_course_public(env):
    client = env["client"]
    _login(client, "studenta@vis.test")
    assert _get(client, env["course_public"]) == 200
    assert _get(client, env["course_public_by_student"]) == 200


def test_student_cannot_read_non_enrolled_course_public(env):
    client = env["client"]
    _login(client, "outsider@vis.test")
    assert _get(client, env["course_public"]) == 403


# ---- 7/8. 教师与课程公共讨论 ---------------------------------------------


def test_teacher_can_read_own_course_public(env):
    client = env["client"]
    _login(client, "teacher@vis.test")
    assert _get(client, env["course_public"]) == 200
    assert _get(client, env["course_public_by_student"]) == 200


def test_teacher_cannot_read_other_course_public(env):
    client = env["client"]
    _login(client, "teacher@vis.test")
    assert _get(client, env["other_course_public"]) == 403


# ---- 历史 NULL fail-closed 专项 -----------------------------------------


def test_legacy_null_session_is_fail_closed(env):
    """visibility=NULL 的历史 purpose=chat 会话不得沿用旧的默认开放行为。"""
    client = env["client"]

    # 创建者本人仍可访问（按 private 处理）。
    _login(client, "studenta@vis.test")
    assert _get(client, env["legacy_null"]) == 200
    assert _get(client, env["legacy_null_plain"]) == 200
    client.post("/api/auth/logout")

    # 同课程的其他学生不可访问（NULL 不再按课程公共讨论放开）。
    _login(client, "studentb@vis.test")
    assert _get(client, env["legacy_null"]) == 403
    client.post("/api/auth/logout")

    # 课程教师同样不可访问学生历史 NULL 讨论。
    _login(client, "teacher@vis.test")
    assert _get(client, env["legacy_null"]) == 403
    assert _get(client, env["legacy_null_plain"]) == 403


# ---- 列表端点同样过滤不可见会话 -----------------------------------------


def test_list_endpoint_filters_invisible_conversations(env):
    client = env["client"]

    _login(client, "studentb@vis.test")
    listed = {item["id"] for item in client.get("/api/conversations").json()}
    assert env["student_a_private"] not in listed
    assert env["legacy_null"] not in listed
    assert env["course_public"] in listed
    client.post("/api/auth/logout")

    _login(client, "teacher@vis.test")
    listed = {item["id"] for item in client.get("/api/conversations").json()}
    assert env["student_a_private"] not in listed
    assert env["legacy_null"] not in listed
    assert env["course_public"] in listed
    assert env["other_course_public"] not in listed
