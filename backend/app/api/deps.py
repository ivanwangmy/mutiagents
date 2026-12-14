from __future__ import annotations

from collections.abc import Callable

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import get_session
from app.models import User
from app.security.csrf import verify_request_origin
from app.security.roles import PLATFORM_ADMIN, TEACHER
from app.security.sessions import AuthenticatedSession, resolve_session

# 首次登录强制改密期间仍可访问的接口
PASSWORD_RESET_ALLOWED_PATHS = frozenset(
    {
        "/api/auth/me",
        "/api/auth/logout",
        "/api/auth/change-password",
    }
)


async def get_current_session(
    request: Request, db: AsyncSession = Depends(get_session)
) -> AuthenticatedSession:
    verify_request_origin(request)

    raw = request.cookies.get(settings.session_cookie_name)
    ctx = await resolve_session(db, raw)
    if ctx is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="未登录或会话已失效"
        )

    if ctx.user.must_change_password:
        path = request.url.path.rstrip("/") or "/"
        if path not in PASSWORD_RESET_ALLOWED_PATHS:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="首次登录需要先修改初始密码",
            )

    if ctx.renewed:
        await db.commit()
    return ctx


async def get_current_user(
    ctx: AuthenticatedSession = Depends(get_current_session),
) -> User:
    return ctx.user


def require_roles(*roles: str) -> Callable[..., object]:
    allowed = frozenset(roles)

    async def dependency(
        ctx: AuthenticatedSession = Depends(get_current_session),
    ) -> AuthenticatedSession:
        if ctx.user.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="当前角色无权执行该操作"
            )
        return ctx

    return dependency


require_admin = require_roles(PLATFORM_ADMIN)
require_teacher = require_roles(TEACHER)
require_login = get_current_session


async def get_optional_session(
    request: Request, db: AsyncSession = Depends(get_session)
) -> AuthenticatedSession | None:
    """解析可选登录会话；未登录或会话无效时返回 None，不抛 401。

    用于「允许匿名访问、但登录后需要把会话归属到当前用户」的接口，
    例如创建对话时记录 created_by，供 Agent 按用户权限检索课程知识。
    """
    raw = request.cookies.get(settings.session_cookie_name)
    if not raw:
        return None
    try:
        ctx = await resolve_session(db, raw)
    except Exception:
        return None
    if ctx is None:
        return None
    if ctx.user.must_change_password:
        return None
    if ctx.renewed:
        await db.commit()
    return ctx
