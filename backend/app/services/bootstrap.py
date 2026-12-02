from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import get_logger
from app.db.session import SessionLocal
from app.models import SystemBootstrapState, User
from app.security.roles import PLATFORM_ADMIN
from app.security.timeutil import utcnow
from app.services.identity import create_user, normalize_email, resolve_default_school

logger = get_logger(__name__)


async def _ensure_state_row(db: AsyncSession) -> SystemBootstrapState:
    """保证单行初始化状态存在，并对该行加锁（PostgreSQL 行锁）。"""
    values = {"id": 1, "admin_initialized": False}
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        stmt = (
            pg_insert(SystemBootstrapState)
            .values(**values)
            .on_conflict_do_nothing(index_elements=["id"])
        )
        await db.execute(stmt)
    elif dialect == "sqlite":
        stmt = (
            sqlite_insert(SystemBootstrapState)
            .values(**values)
            .on_conflict_do_nothing(index_elements=["id"])
        )
        await db.execute(stmt)
    else:  # pragma: no cover - 其他方言仅做保守处理
        existing = await db.get(SystemBootstrapState, 1)
        if existing is None:
            db.add(SystemBootstrapState(**values))
            await db.flush()

    state = (
        await db.execute(
            select(SystemBootstrapState)
            .where(SystemBootstrapState.id == 1)
            .with_for_update()
        )
    ).scalar_one()
    return state


async def initialize_admin_from_env() -> dict[str, Any]:
    """仅在“数据库无管理员且未初始化”时创建首个管理员。

    并发安全依赖：单行状态表的行锁 + `users.email` 唯一约束 + 单事务。
    环境变量中的初始凭据在初始化完成后不再具备创建/重置管理员的能力。
    """
    if not settings.admin_bootstrap_configured:
        return {"created": False, "reason": "not_configured"}

    email = normalize_email(settings.admin_bootstrap_email)
    try:
        async with SessionLocal() as db:
            async with db.begin():
                state = await _ensure_state_row(db)
                if state.admin_initialized:
                    return {"created": False, "reason": "already_initialized"}

                admin_count = int(
                    (
                        await db.execute(
                            select(func.count())
                            .select_from(User)
                            .where(User.role == PLATFORM_ADMIN)
                        )
                    ).scalar_one()
                )
                if admin_count > 0:
                    state.admin_initialized = True
                    state.admin_initialized_at = utcnow()
                    return {"created": False, "reason": "admin_exists"}

                existing = (
                    await db.execute(select(User).where(User.email == email))
                ).scalar_one_or_none()
                if existing is not None:
                    logger.warning(
                        "首个管理员初始化跳过：初始邮箱已被其他账号占用"
                    )
                    return {"created": False, "reason": "email_taken"}

                school = await resolve_default_school(db)
                user = await create_user(
                    db,
                    email=email,
                    password=settings.admin_bootstrap_password,
                    name=settings.admin_bootstrap_name,
                    role=PLATFORM_ADMIN,
                    school_id=school.id,
                    must_change_password=True,
                )
                state.admin_initialized = True
                state.admin_initialized_at = utcnow()
                state.admin_user_id = user.id
                return {"created": True, "reason": "created", "user_id": user.id}
    except IntegrityError:
        # 并发下唯一约束冲突：回滚后重新确认初始化状态，不重复创建
        logger.warning("首个管理员初始化遇到并发冲突，已回滚并确认状态")
        async with SessionLocal() as db:
            state = await db.get(SystemBootstrapState, 1)
            if state is not None and state.admin_initialized:
                return {"created": False, "reason": "already_initialized"}
        return {"created": False, "reason": "conflict"}


async def bootstrap_state(db: AsyncSession) -> SystemBootstrapState | None:
    return await db.get(SystemBootstrapState, 1)
