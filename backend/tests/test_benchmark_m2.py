from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.db.base import Base
from app.db.session import get_session as original_get_session
from app.main import app
from app.models import (
    Agent,
    BenchmarkEnvironment,
    Message,
    School,
    TaskExecution,
    User,
)
from app.security.benchmark_reset import reset_benchmark_sqlite
from app.security.timeutil import utcnow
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


def test_m2_context_readback_and_continuity(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path / "benchmark_eval"
    root.mkdir()
    path = root / "bench_m2.sqlite3"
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

    captured_blocks: list[str] = []

    class _FakeBroker:
        async def emit(self, *args, **kwargs):
            return None

    async def _fake_multi(*args, **kwargs):
        captured_blocks.append(str(kwargs.get("classroom_context_block") or ""))
        task_id = args[0]
        async with factory() as session:
            task = await session.get(TaskExecution, task_id)
            task.status = "completed"
            task.finished_at = utcnow()
            session.add(
                Message(
                    conversation_id=task.conversation_id,
                    task_id=task.id,
                    sender_type="agent",
                    sender_agent_id="alex",
                    receiver_agent_id="mia",
                    message_type="answer",
                    content="（合成）Agent 已根据当前页回答。",
                )
            )
            await session.commit()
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
                "title": "翻页连续性",
                "slides": [
                    {"index": 1, "title": "旧页", "text": "（合成）第一页内容"},
                    {"index": 2, "title": "中间页", "text": "（合成）第二页内容"},
                    {"index": 3, "title": "新页", "text": "（合成）第三页内容"},
                ],
                "agents": ["alex", "mia"],
                "initial_slide_index": 1,
            },
        )
        assert fixture.status_code == 201, fixture.text
        session_id = fixture.json()["session_id"]

        def run(slide_index: int, history: list[int], version: str, extra: str) -> str:
            response = client.post(
                "/api/eval/agent-run",
                json={
                    "session_id": session_id,
                    "agent_ids": ["alex", "mia"],
                    "question": "请依据当前页回答",
                    "slide_index": slide_index,
                    "slide_snapshot": {
                        "title": f"第{slide_index}页",
                        "text": f"（显式）第{slide_index}页正文",
                        "elements": [],
                        "notes": None,
                        "parse_limited": False,
                    },
                    "page_context_version": version,
                    "history_slide_indices": history,
                    "context": extra,
                    "page_switch_event": True,
                    "wait": True,
                },
            )
            assert response.status_code == 202, response.text
            return response.json()["task_id"]

        task1 = run(2, [1], "pv-m2-1", "RUN1_ONLY_MARKER")
        task2 = run(3, [2], "pv-m2-2", "RUN2 context")

        ctx1 = client.get(f"/api/eval/tasks/{task1}/classroom-context")
        ctx2 = client.get(f"/api/eval/tasks/{task2}/classroom-context")
        assert ctx1.status_code == 200, ctx1.text
        assert ctx2.status_code == 200, ctx2.text
        first = ctx1.json()
        second = ctx2.json()

        assert first["context"]["current_slide_index"] == 2
        assert first["context"]["page_context_version"] == "pv-m2-1"
        assert set(first["available_pages"]) == {1, 2}
        assert "RUN1_ONLY_MARKER" in first["rendered_block"]

        assert second["context"]["current_slide_index"] == 3
        assert second["context"]["page_context_version"] == "pv-m2-2"
        assert set(second["available_pages"]) == {2, 3}
        assert "[p2]" in second["rendered_block"]
        assert "RUN1_ONLY_MARKER" not in second["rendered_block"]
        assert "第3页正文" in second["rendered_block"]

        execution = client.get(f"/api/eval/tasks/{task2}/execution")
        assert execution.status_code == 200, execution.text
        payload = execution.json()
        assert payload["status"] == "completed"
        assert payload["agent_messages"]
        assert "Agent 已根据当前页回答" in payload["output"]
        assert payload["token_usage"]["prompt_tokens"] >= 0

        assert len(captured_blocks) == 2
        assert "[p2]" in captured_blocks[1]
        assert "RUN1_ONLY_MARKER" not in captured_blocks[1]
    finally:
        client.close()
        app.dependency_overrides.clear()

    asyncio.run(async_engine.dispose())
    result = asyncio.run(reset_benchmark_sqlite(path, MARKER))
    assert result["deleted"] is True
