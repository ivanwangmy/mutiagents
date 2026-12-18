"""Benchmark 合成用户 Session 注入助手。

仅向 Benchmark 专用库中的合成用户（``bench-*@*.invalid``）签发会话，
不调用密码登录，不修改生产认证流程。
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import School, User
from app.security.benchmark_guard import (
    assert_benchmark_marker,
    validate_benchmark_database_url,
)
from app.security.sessions import AuthenticatedSession, create_session, resolve_session


async def issue_benchmark_session(
    db: AsyncSession,
    *,
    email: str = "bench-student@example.invalid",
    marker: str | None = None,
) -> tuple[str, AuthenticatedSession]:
    """签发并返回 (明文 token, 已解析会话)。"""
    validate_benchmark_database_url(marker=marker)
    await assert_benchmark_marker(db, expected_marker=marker)
    expected_marker = marker or settings.benchmark_env_marker

    if not (email.startswith("bench-") and email.endswith(".invalid")):
        raise ValueError("只能为 bench-*@*.invalid 合成用户注入会话")

    school = (
        await db.execute(select(School).where(School.code == expected_marker))
    ).scalars().first()
    if school is None:
        raise RuntimeError("Benchmark 学校标记不存在，拒绝注入会话")

    user = (
        await db.execute(
            select(User).where(User.email == email, User.school_id == school.id)
        )
    ).scalars().first()
    if user is None or user.status != "active":
        raise RuntimeError("Benchmark 合成用户不存在或不可用")

    raw_token = await create_session(db, user)
    ctx = await resolve_session(db, raw_token)
    if ctx is None:
        raise RuntimeError("Benchmark Session 创建后无法解析")
    return raw_token, ctx
