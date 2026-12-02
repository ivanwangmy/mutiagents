from __future__ import annotations

import asyncio
import sys

import pytest

if sys.platform == "win32":
    # psycopg 3 异步模式不支持 ProactorEventLoop
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


@pytest.fixture(scope="session", autouse=True)
def _load_agent_registry() -> None:
    """生产环境在 lifespan 中加载 registry；TestClient 不触发 lifespan，这里补齐。"""
    from app.agents.registry import registry
    from app.skills.registry import skills_registry

    registry.load()
    skills_registry.load()
