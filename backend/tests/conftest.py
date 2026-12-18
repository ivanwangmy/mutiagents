from __future__ import annotations

import asyncio
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

if sys.platform == "win32":
    # psycopg 3 异步模式不支持 ProactorEventLoop
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

# 测试必须使用隔离 SQLite，避免继承 .env 中不可达的 PostgreSQL 配置。
# 该设置须在 app.core.config.settings 被导入前完成；用例仍可通过 monkeypatch 覆盖。
_TEST_DB_DIR = Path(tempfile.mkdtemp(prefix="edumais-system-test-"))
_TEST_DB_PATH = _TEST_DB_DIR / "test_system.sqlite3"
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_TEST_DB_PATH.as_posix()}"


@pytest.fixture(scope="session", autouse=True)
def _cleanup_test_database() -> None:
    yield
    shutil.rmtree(_TEST_DB_DIR, ignore_errors=True)


@pytest.fixture(scope="session", autouse=True)
def _load_agent_registry() -> None:
    """生产环境在 lifespan 中加载 registry；TestClient 不触发 lifespan，这里补齐。"""
    from app.agents.registry import registry
    from app.skills.registry import skills_registry

    registry.load()
    skills_registry.load()
