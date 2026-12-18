from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.agents.registry import registry
from app.agents.seed import seed_agents
from app.api.router import api_router
from app.core.config import settings
from app.core.logging import get_logger, setup_logging
from app.db.session import SessionLocal, init_db
from app.events import event_broker
from app.memory.runtime import memory_runtime
from app.security.benchmark_guard import validate_benchmark_database_url
from app.security.sessions import cleanup_sessions
from app.services.bootstrap import initialize_admin_from_env
from app.skills.registry import skills_registry

logger = get_logger(__name__)


async def _session_cleanup_loop() -> None:
    """定期清理过期/已撤销的会话记录（不影响仍然有效的会话）。"""
    while True:
        await asyncio.sleep(settings.session_cleanup_interval_seconds)
        try:
            async with SessionLocal() as session:
                removed = await cleanup_sessions(session)
                await session.commit()
            if removed:
                logger.info("已清理过期会话 %s 条", removed)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - 后台任务不能因异常退出
            logger.exception("清理过期会话失败")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    setup_logging()
    settings.ensure_data_dir()
    if settings.benchmark_eval_mode:
        benchmark_target = validate_benchmark_database_url()
        logger.info(
            "Benchmark 模式已启用；数据库实例=%s 名称=%s 标记=%s",
            benchmark_target.instance,
            benchmark_target.name,
            benchmark_target.marker,
        )
    registry.load()
    skills_registry.load()
    await init_db()
    async with SessionLocal() as session:
        await seed_agents(session)
    logger.info("数据库初始化完成：%s", "sqlite" if settings.is_sqlite else "postgresql")

    bootstrap_result = await initialize_admin_from_env()
    if bootstrap_result.get("created"):
        logger.info("首次管理员初始化完成")
    elif bootstrap_result.get("reason") not in {
        "not_configured",
        "already_initialized",
        "admin_exists",
    }:
        logger.warning("首次管理员初始化未创建：%s", bootstrap_result.get("reason"))

    await event_broker.startup()
    await memory_runtime.start()
    cleanup_task = asyncio.create_task(_session_cleanup_loop())
    logger.info("模型：%s（已配置密钥：%s）", settings.model_name, settings.model_configured)
    yield
    cleanup_task.cancel()
    with suppress(asyncio.CancelledError):
        await cleanup_task
    await memory_runtime.stop()
    await event_broker.shutdown()
    logger.info("应用关闭")


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)
