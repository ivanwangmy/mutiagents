"""第五轮 S1：知识工具补齐的行为测试。

覆盖：

- 课程关系工具只返回已审核培养方案先修/后续与带证据的跨课程知识关联；
- 非课程教师被拒绝；
- 学习资源工具支持 catalog / search / knowledge_point 三种模式；
- 资源只来自已审核来源，找不到时返回 unknown，不编造；
- 工具通过当前对话解析真实登录用户，未登录时拒绝。
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401
from app.api.deps import get_session as original_get_session
from app.core.agent_context import AgentToolRuntime, agent_tool_runtime
from app.core.config import settings
from app.db.base import Base
from app.main import app
from app.models import Agent, Conversation, User

from tests.test_knowledge_center import PASSWORD, _import, _login, _seed  # noqa: E402


@contextmanager
def _runtime(conversation_id: str | None) -> Iterator[None]:
    token = agent_tool_runtime.set(
        AgentToolRuntime(conversation_id=conversation_id, task_id="task-test", agent_id="mia")
    )
    try:
        yield
    finally:
        agent_tool_runtime.reset(token)


@pytest.fixture()
def env(tmp_path: Path, monkeypatch) -> Iterator[dict]:
    monkeypatch.setattr(settings, "upload_root", str(tmp_path / "uploads"))
    path = tmp_path / "knowledge_tools.db"
    sync_engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(sync_engine)
    factory = sessionmaker(bind=sync_engine, expire_on_commit=False)
    with factory() as session:
        ids = _seed(session)
        for agent_id in ("alex", "mia", "ethan"):
            session.add(
                Agent(
                    id=agent_id,
                    name=agent_id,
                    role="assistant",
                    avatar_url=f"/agents/{agent_id}.png",
                    theme_color="#000000",
                    short_description=agent_id,
                )
            )
        other_teacher = session.execute(
            select(User).where(User.email == "other@know.test")
        ).scalar_one()
        student_conv = Conversation(
            created_by=ids["student_id"],
            title="学生课堂",
            course_id=ids["course_id"],
            selected_agent_ids=["alex", "mia", "ethan"],
        )
        teacher_conv = Conversation(
            created_by=ids["teacher_id"],
            title="教师课堂",
            course_id=ids["course_id"],
            selected_agent_ids=["mia"],
        )
        other_teacher_conv = Conversation(
            created_by=other_teacher.id,
            title="其他教师课堂",
            course_id=ids["other_course_id"],
            selected_agent_ids=["mia"],
        )
        anon_conv = Conversation(title="匿名课堂", course_id=ids["course_id"])
        session.add_all([student_conv, teacher_conv, other_teacher_conv, anon_conv])
        session.commit()
        ids.update(
            {
                "other_teacher_id": other_teacher.id,
                "student_conv_id": student_conv.id,
                "teacher_conv_id": teacher_conv.id,
                "other_teacher_conv_id": other_teacher_conv.id,
                "anon_conv_id": anon_conv.id,
            }
        )
    sync_engine.dispose()

    engine = create_async_engine(
        f"sqlite+aiosqlite:///{path}",
        poolclass=NullPool,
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
    # 工具 handler 直接打开 SessionLocal，测试中指向同一 SQLite 文件。
    monkeypatch.setattr(
        "app.tools.builtin.course_relation_query.SessionLocal", session_factory
    )
    monkeypatch.setattr(
        "app.tools.builtin.learning_resource_query.SessionLocal", session_factory
    )
    monkeypatch.setattr(
        "app.tools.builtin.exercise_generate.SessionLocal", session_factory
    )
    client = TestClient(app)
    try:
        yield {"client": client, "session_factory": session_factory, **ids}
    finally:
        app.dependency_overrides.clear()
        asyncio.run(engine.dispose())


@pytest.fixture()
def imported(env: dict) -> dict:
    client = env["client"]
    _login(client, "admin@know.test")
    source = _import(client, env["version_id"])
    detail = client.get(f"/api/admin/knowledge/sources/{source['id']}")
    assert detail.status_code == 200, detail.text
    client.post("/api/auth/logout")
    return {**env, "source": source, "points": detail.json()["points"]}


def test_course_relation_returns_approved_prerequisite(imported: dict) -> None:
    from app.tools.builtin.course_relation_query import _handler

    with _runtime(imported["student_conv_id"]):
        result = asyncio.run(_handler({"direction": "all"}))

    assert result["ok"] is True
    assert result["unknown"] is False
    assert result["course"]["id"] == imported["course_id"]
    assert "微观经济学" in [item["name"] for item in result["prerequisites"]]
    assert result["knowledge_relations"]
    relation = result["knowledge_relations"][0]
    assert relation["evidence"]
    assert relation["course"]["name"] == "微观经济学"


def test_course_relation_rejects_unrelated_teacher(imported: dict) -> None:
    from app.tools.builtin.course_relation_query import _handler

    with _runtime(imported["other_teacher_conv_id"]):
        result = asyncio.run(_handler({"course_id": imported["course_id"]}))

    assert result["ok"] is False
    assert result["reason"] == "course_forbidden"


def test_learning_resource_catalog_returns_approved_sources(imported: dict) -> None:
    from app.tools.builtin.learning_resource_query import _handler

    with _runtime(imported["teacher_conv_id"]):
        result = asyncio.run(_handler({}))

    assert result["ok"] is True
    assert result["unknown"] is False
    assert result["mode"] == "catalog"
    assert result["resources"]
    assert all(item["trust_status"] == "approved" for item in result["resources"])
    assert any(item["source_type"] == "curriculum" for item in result["resources"])


def test_learning_resource_search_and_honest_unknown(imported: dict) -> None:
    from app.tools.builtin.learning_resource_query import _handler

    with _runtime(imported["student_conv_id"]):
        found = asyncio.run(_handler({"query": "宏观经济学", "limit": 3}))
        missing = asyncio.run(_handler({"query": "量子纠缠的贝尔不等式"}))

    assert found["ok"] is True
    assert found["mode"] == "search"
    assert found["unknown"] is False
    assert found["resources"][0]["title"]
    assert missing["unknown"] is True
    assert missing["resources"] == []


def test_learning_resource_point_mode(imported: dict) -> None:
    from app.tools.builtin.learning_resource_query import _handler

    point = next(item for item in imported["points"] if "宏观" in item["name"])
    with _runtime(imported["student_conv_id"]):
        result = asyncio.run(_handler({"knowledge_point_id": point["id"]}))

    assert result["mode"] == "knowledge_point"
    assert result["unknown"] is False
    assert result["knowledge_point"]["name"] == point["name"]
    assert result["resources"]
    assert all(item["source_id"] for item in result["resources"])


def test_learning_resource_rejects_other_course_teacher(imported: dict) -> None:
    from app.tools.builtin.learning_resource_query import _handler

    with _runtime(imported["other_teacher_conv_id"]):
        result = asyncio.run(_handler({"course_id": imported["course_id"]}))

    assert result["ok"] is False
    assert result["reason"] == "course_forbidden"


def test_knowledge_tools_require_authenticated_user(imported: dict) -> None:
    from app.tools.builtin.course_relation_query import _handler as relation
    from app.tools.builtin.learning_resource_query import _handler as resource

    with _runtime(imported["anon_conv_id"]):
        assert asyncio.run(relation({}))["reason"] == "unauthenticated"
        assert asyncio.run(resource({}))["reason"] == "unauthenticated"
