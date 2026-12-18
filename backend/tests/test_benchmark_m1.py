from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.db.base import Base
from app.db.session import get_session as original_get_session
from app.main import app
from app.models import (
    Agent,
    BenchmarkEnvironment,
    ClassroomEvent,
    ClassroomSession,
    Conversation,
    Message,
    School,
    TaskExecution,
    User,
)
from app.security.benchmark_reset import reset_benchmark_sqlite
from app.services import task_service

MARKER = "BENCH-EVAL-LOCAL"


def _seed(path: Path) -> None:
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    with sessionmaker(engine, expire_on_commit=False)() as session:
        school = School(name="Benchmark 独立评测环境", code=MARKER)
        session.add(school)
        session.flush()
        session.add(BenchmarkEnvironment(marker=MARKER, school_id=school.id, enabled=True))
        session.add(
            User(
                school_id=school.id,
                email="bench-teacher@example.invalid",
                name="bench teacher",
                role="teacher",
                status="active",
            )
        )
        session.add(
            User(
                school_id=school.id,
                email="bench-student@example.invalid",
                name="bench student",
                role="student",
                status="active",
            )
        )
        for agent_id in ("alex", "mia", "ethan"):
            session.add(
                Agent(
                    id=agent_id,
                    name=agent_id.title(),
                    role="assistant",
                    avatar_url=f"/agents/{agent_id}.png",
                    theme_color="#000000",
                    short_description="benchmark",
                    introduction="benchmark",
                    personality_tags=[],
                )
            )
        session.commit()
    engine.dispose()


def test_m1_explicit_context_injection(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path / "benchmark_eval"
    root.mkdir()
    path = root / "bench_m1.sqlite3"
    _seed(path)
    url = f"sqlite+aiosqlite:///{path.as_posix()}"

    monkeypatch.setattr(settings, "benchmark_db_root", str(root))
    monkeypatch.setattr(settings, "benchmark_eval_mode", True)
    monkeypatch.setattr(settings, "benchmark_env_marker", MARKER)
    monkeypatch.setattr(settings, "database_url", url)

    async_engine = create_async_engine(url, poolclass=None)
    factory = async_sessionmaker(async_engine, expire_on_commit=False, autoflush=False)

    async def override():
        async with factory() as session:
            yield session

    class _FakeBroker:
        async def emit(self, *args, **kwargs):
            return None

    captured: dict = {}

    async def _fake_multi(*args, **kwargs):
        captured.update(kwargs)
        return None

    monkeypatch.setattr(task_service, "SessionLocal", factory)
    monkeypatch.setattr(task_service, "event_broker", _FakeBroker())
    monkeypatch.setattr(task_service, "_run_multi_task", _fake_multi)

    app.dependency_overrides[original_get_session] = override
    client = TestClient(app)
    try:
        fixture = client.post(
            "/api/eval/classroom-fixture",
            json={
                "title": "导数上下文",
                "slides": [
                    {"index": 1, "text": "（合成）割线定义"},
                    {"index": 2, "text": "（合成）切线斜率"},
                    {"index": 3, "text": "（合成）极限过程"},
                ],
                "agents": ["alex", "mia"],
                "initial_slide_index": 2,
            },
        )
        assert fixture.status_code == 201, fixture.text
        session_id = fixture.json()["session_id"]

        response = client.post(
            "/api/eval/agent-run",
            json={
                "session_id": session_id,
                "agent_ids": ["alex", "mia"],
                "question": "请解释当前页与前一页的关系",
                "slide_index": 2,
                "slide_snapshot": {
                    "title": "切线斜率",
                    "text": "（显式快照）切线的斜率等于瞬时变化率",
                    "elements": ["formula"],
                    "notes": "仅使用可见页",
                    "parse_limited": False,
                },
                "page_context_version": "pv-m1-002",
                "history_slide_indices": [1, 3],
                "conversation_history": [
                    {
                        "sender_type": "user",
                        "message_type": "question",
                        "content": "（合成）上一页讲了什么？",
                    },
                    {
                        "sender_type": "agent",
                        "sender_agent_id": "alex",
                        "receiver_agent_id": "mia",
                        "message_type": "handoff",
                        "content": "（合成）请你补充公式。",
                    },
                ],
                "context": "（合成）显式补充：只依据可见页。",
                "page_switch_event": True,
                "wait": True,
            },
        )
        assert response.status_code == 202, response.text
        body = response.json()
        assert body["page_context_version"] == "pv-m1-002"
        assert body["injected_pages"] == [1, 2, 3]
        assert body["conversation_history_injected"] == 2
        assert body["page_switch_event_recorded"] is True
        assert "当前页：第 2 页" in body["rendered_block"]
        assert "[p1]" in body["rendered_block"]
        assert "[p3]" in body["rendered_block"]

        engine = create_engine(f"sqlite:///{path}")
        session = sessionmaker(engine)()
        try:
            task = session.scalar(select(TaskExecution))
            assert task is not None
            assert task.classroom_context["current_slide_index"] == 2
            assert task.classroom_context["page_context_version"] == "pv-m1-002"
            assert set(task.classroom_context["available_pages"]) == {1, 2, 3}
            assert task.classroom_context["context_scope"] == "explicit"

            message_count = session.scalar(select(func.count()).select_from(Message))
            assert message_count == 3

            event = session.scalar(select(ClassroomEvent))
            assert event is not None
            assert event.event_type == "slide_change"
            assert event.payload["page_context_version"] == "pv-m1-002"
            classroom = session.scalar(select(ClassroomSession))
            assert classroom is not None
        finally:
            session.close()
            engine.dispose()

        block = captured.get("classroom_context_block") or ""
        assert "【课堂课件上下文】" in block
        assert "切线斜率" in block
        assert "(显式快照)" in block or "（显式快照）" in block
    finally:
        client.close()
        app.dependency_overrides.clear()

    asyncio.run(async_engine.dispose())
    result = asyncio.run(reset_benchmark_sqlite(path, MARKER))
    assert result["deleted"] is True
