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
    ClassroomParticipant,
    ClassroomSession,
    Conversation,
    Course,
    Presentation,
    School,
    Slide,
    User,
    UserSession,
)
from app.security.benchmark_reset import reset_benchmark_sqlite

MARKER = "BENCH-EVAL-LOCAL"


def _seed_benchmark_db(path: Path) -> None:
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    with sessionmaker(engine, expire_on_commit=False)() as session:
        school = School(name="Benchmark 独立评测环境", code=MARKER)
        session.add(school)
        session.flush()
        session.add(
            BenchmarkEnvironment(marker=MARKER, school_id=school.id, enabled=True)
        )
        for email, role, name in (
            ("bench-teacher@example.invalid", "teacher", "Benchmark 合成教师"),
            ("bench-student@example.invalid", "student", "Benchmark 合成学生"),
        ):
            session.add(
                User(
                    school_id=school.id,
                    email=email,
                    name=name,
                    role=role,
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
                    short_description="benchmark fixture",
                    introduction="benchmark fixture",
                    personality_tags=[],
                )
            )
        session.commit()
    engine.dispose()


def test_m3_creates_isolated_fixture(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path / "benchmark_eval"
    root.mkdir()
    path = root / "bench_m3.sqlite3"
    _seed_benchmark_db(path)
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

    app.dependency_overrides[original_get_session] = override
    client = TestClient(app)
    try:
        response = client.post(
            "/api/eval/classroom-fixture",
            json={
                "title": "导数几何意义",
                "slides": [
                    {"index": 1, "title": "割线", "text": "（合成）割线斜率"},
                    {"index": 2, "title": "切线", "text": "（合成）切线斜率"},
                    {"index": 3, "title": "极限", "text": "（合成）极限定义"},
                ],
                "agents": ["alex", "mia"],
                "initial_slide_index": 2,
                "navigation_mode": "synchronized",
            },
        )
        assert response.status_code == 201, response.text
        body = response.json()
        assert body["isolated"] is True
        assert body["marker"] == MARKER
        assert body["slide_count"] == 3
        assert body["initial_slide_index"] == 2
        assert body["teacher_token"] and body["student_token"]

        engine = create_engine(f"sqlite:///{path}")
        session = sessionmaker(engine)()
        try:
            session_count = session.scalar(
                select(func.count()).select_from(ClassroomSession)
            )
            slide_count = session.scalar(select(func.count()).select_from(Slide))
            conv_count = session.scalar(select(func.count()).select_from(Conversation))
            course = session.scalar(select(Course))
            presentation = session.scalar(select(Presentation))
            participant = session.scalar(select(ClassroomParticipant))
            user_emails = set(session.scalars(select(User.email)).all())
            session_rows = session.scalar(select(func.count()).select_from(UserSession))
            assert session_count == 1
            assert slide_count == 3
            assert conv_count == 1
            assert course.school_id is not None
            assert presentation.title == "导数几何意义"
            assert participant.role == "student"
            assert user_emails == {
                "bench-teacher@example.invalid",
                "bench-student@example.invalid",
            }
            assert session_rows == 2
        finally:
            session.close()
            engine.dispose()

        client.cookies.set(settings.session_cookie_name, body["student_token"])
        detail = client.get(f"/api/classroom-sessions/{body['session_id']}")
        assert detail.status_code == 200, detail.text
        assert detail.json()["id"] == body["session_id"]

        invalid = client.post(
            "/api/eval/classroom-fixture",
            json={
                "title": "无效夹具",
                "slides": [{"index": 2, "text": "（合成）页码不连续"}],
                "agents": ["alex"],
                "initial_slide_index": 2,
            },
        )
        assert invalid.status_code == 422
    finally:
        client.close()
        app.dependency_overrides.clear()

    asyncio.run(async_engine.dispose())
    reset_result = asyncio.run(reset_benchmark_sqlite(path, MARKER))
    assert reset_result["deleted"] is True
    assert not path.exists()
