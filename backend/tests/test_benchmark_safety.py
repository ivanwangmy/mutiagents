from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from sqlalchemy import create_engine, delete
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.db.base import Base
from app.models import BenchmarkEnvironment, School, User
from app.security.benchmark_guard import (
    BenchmarkModeDisabled,
    UnsafeBenchmarkDatabase,
    assert_benchmark_marker,
    validate_benchmark_database_url,
)
from app.security.benchmark_reset import preflight_benchmark_sqlite, reset_benchmark_sqlite
from app.security.benchmark_session import issue_benchmark_session

MARKER = "BENCH-EVAL-LOCAL"


def _make_benchmark_db(tmp_path: Path, monkeypatch) -> tuple[Path, str]:
    root = tmp_path / "benchmark_eval"
    root.mkdir(parents=True, exist_ok=True)
    path = root / "bench_test.sqlite3"

    sync_engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(sync_engine)
    with sessionmaker(sync_engine, expire_on_commit=False)() as session:
        school = School(name="Benchmark 独立评测环境", code=MARKER)
        session.add(school)
        session.flush()
        session.add(
            BenchmarkEnvironment(
                marker=MARKER,
                school_id=school.id,
                enabled=True,
                description="test marker",
            )
        )
        session.add(
            User(
                school_id=school.id,
                email="bench-student@example.invalid",
                name="Benchmark 合成学生",
                role="student",
                status="active",
            )
        )
        session.commit()
    sync_engine.dispose()

    url = f"sqlite+aiosqlite:///{path.as_posix()}"
    monkeypatch.setattr(settings, "benchmark_db_root", str(root))
    monkeypatch.setattr(settings, "benchmark_eval_mode", True)
    monkeypatch.setattr(settings, "benchmark_env_marker", MARKER)
    monkeypatch.setattr(settings, "database_url", url)
    return path, url


def test_benchmark_mode_defaults_to_off(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(settings, "benchmark_eval_mode", False)
    monkeypatch.setattr(settings, "benchmark_env_marker", MARKER)
    candidate = f"sqlite+aiosqlite:///{ (tmp_path / 'bench_x.sqlite3').as_posix() }"
    with pytest.raises(BenchmarkModeDisabled):
        validate_benchmark_database_url(candidate)


def test_production_database_url_is_refused(tmp_path: Path, monkeypatch) -> None:
    _, _ = _make_benchmark_db(tmp_path, monkeypatch)
    production_url = "postgresql+asyncpg://user:password@localhost:5432/app_production"
    with pytest.raises(UnsafeBenchmarkDatabase):
        validate_benchmark_database_url(production_url)


def test_benchmark_url_and_marker_are_verified(tmp_path: Path, monkeypatch) -> None:
    path, url = _make_benchmark_db(tmp_path, monkeypatch)

    target = validate_benchmark_database_url(url)
    assert target.instance == str(path.resolve())
    assert target.name == "bench_test"
    assert target.marker == MARKER

    async def check() -> None:
        engine = create_async_engine(url)
        try:
            factory = async_sessionmaker(engine, expire_on_commit=False)
            async with factory() as session:
                verified = await assert_benchmark_marker(session)
                assert verified.name == "bench_test"
        finally:
            await engine.dispose()

    asyncio.run(check())


def test_missing_marker_refuses_preflight(tmp_path: Path, monkeypatch) -> None:
    path, _ = _make_benchmark_db(tmp_path, monkeypatch)
    sync_engine = create_engine(f"sqlite:///{path}")
    with sessionmaker(sync_engine)() as session:
        session.execute(delete(BenchmarkEnvironment))
        session.commit()
    sync_engine.dispose()

    with pytest.raises(UnsafeBenchmarkDatabase):
        asyncio.run(preflight_benchmark_sqlite(path, MARKER))


def test_production_path_refuses_reset(tmp_path: Path, monkeypatch) -> None:
    _make_benchmark_db(tmp_path, monkeypatch)
    production_path = Path("D:/production-data/app.sqlite3")
    with pytest.raises(UnsafeBenchmarkDatabase):
        asyncio.run(preflight_benchmark_sqlite(production_path, MARKER))


def test_reset_deletes_only_twice_checked_benchmark_db(tmp_path: Path, monkeypatch) -> None:
    path, _ = _make_benchmark_db(tmp_path, monkeypatch)
    result = asyncio.run(reset_benchmark_sqlite(path, MARKER))
    assert result["deleted"] is True
    assert result["checks"] == 2
    assert not path.exists()


def test_session_injection_rejects_non_benchmark_email(tmp_path: Path, monkeypatch) -> None:
    _, url = _make_benchmark_db(tmp_path, monkeypatch)

    async def check() -> None:
        engine = create_async_engine(url)
        try:
            factory = async_sessionmaker(engine, expire_on_commit=False)
            async with factory() as session:
                token, ctx = await issue_benchmark_session(session)
                assert token
                assert ctx.user.email == "bench-student@example.invalid"
                with pytest.raises(ValueError):
                    await issue_benchmark_session(
                        session, email="real-student@university.edu"
                    )
                await session.commit()
        finally:
            await engine.dispose()

    asyncio.run(check())
