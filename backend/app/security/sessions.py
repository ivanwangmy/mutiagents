from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from fastapi import Request
from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import User, UserSession
from app.security.timeutil import as_utc, utcnow


@dataclass
class AuthenticatedSession:
    token_hash: str
    user: User
    row: UserSession
    renewed: bool = False


def generate_token() -> str:
    return secrets.token_urlsafe(settings.session_token_bytes)


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _digest(value: str | None) -> str | None:
    if not value:
        return None
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _request_hashes(request: Request | None) -> tuple[str | None, str | None]:
    if request is None:
        return None, None
    ip = request.client.host if request.client else None
    return _digest(ip), _digest(request.headers.get("user-agent"))


async def create_session(
    db: AsyncSession, user: User, request: Request | None = None
) -> str:
    """创建会话并返回明文 Token；数据库只保存哈希。"""
    now = utcnow()
    raw = generate_token()
    idle_seconds = min(settings.session_idle_seconds, settings.session_absolute_seconds)
    absolute_seconds = settings.session_absolute_seconds
    ip_hash, ua_hash = _request_hashes(request)
    row = UserSession(
        token_hash=hash_token(raw),
        user_id=user.id,
        created_at=now,
        last_seen_at=now,
        idle_expires_at=now + timedelta(seconds=idle_seconds),
        absolute_expires_at=now + timedelta(seconds=absolute_seconds),
        ip_hash=ip_hash,
        ua_hash=ua_hash,
    )
    db.add(row)
    user.last_login_at = now
    await db.flush()
    return raw


async def resolve_session(
    db: AsyncSession, raw_token: str | None, *, renew: bool = True
) -> AuthenticatedSession | None:
    if not raw_token:
        return None
    row = await db.get(UserSession, hash_token(raw_token))
    if row is None or row.revoked_at is not None:
        return None

    now = utcnow()
    absolute = as_utc(row.absolute_expires_at)
    idle = as_utc(row.idle_expires_at)
    if absolute is None or absolute <= now:
        return None
    if idle is None or idle <= now:
        return None

    user = await db.get(User, row.user_id)
    if user is None or user.status != "active" or user.deleted_at is not None:
        return None

    renewed = False
    last_seen = as_utc(row.last_seen_at)
    if (
        renew
        and last_seen is not None
        and (now - last_seen).total_seconds() >= settings.session_renew_interval_seconds
    ):
        row.last_seen_at = now
        row.idle_expires_at = min(
            now + timedelta(seconds=settings.session_idle_seconds), absolute
        )
        renewed = True

    return AuthenticatedSession(
        token_hash=row.token_hash, user=user, row=row, renewed=renewed
    )


async def revoke_session(
    db: AsyncSession, token_hash: str, reason: str = "logout"
) -> None:
    await db.execute(
        update(UserSession)
        .where(UserSession.token_hash == token_hash, UserSession.revoked_at.is_(None))
        .values(revoked_at=utcnow(), revoked_reason=reason)
    )


async def revoke_all_sessions(
    db: AsyncSession, user_id: str, reason: str, *, keep_token_hash: str | None = None
) -> None:
    stmt = update(UserSession).where(
        UserSession.user_id == user_id, UserSession.revoked_at.is_(None)
    )
    if keep_token_hash:
        stmt = stmt.where(UserSession.token_hash != keep_token_hash)
    await db.execute(stmt.values(revoked_at=utcnow(), revoked_reason=reason))


async def cleanup_sessions(db: AsyncSession, *, grace_hours: int = 24) -> int:
    """清理已撤销或已过期的会话记录，不影响仍然有效的会话。"""
    now = utcnow()
    cutoff = now - timedelta(hours=grace_hours)
    result = await db.execute(
        delete(UserSession)
        .where(
            or_(
                UserSession.revoked_at.is_not(None),
                UserSession.idle_expires_at <= cutoff,
                UserSession.absolute_expires_at <= cutoff,
            )
        )
        .execution_options(synchronize_session=False)
    )
    return int(result.rowcount or 0)


async def active_session_count(db: AsyncSession, user_id: str) -> int:
    now = utcnow()
    rows = await db.execute(
        select(UserSession.token_hash).where(
            UserSession.user_id == user_id,
            UserSession.revoked_at.is_(None),
            UserSession.idle_expires_at > now,
            UserSession.absolute_expires_at > now,
        )
    )
    return len(rows.scalars().all())


def set_session_cookie(response, raw_token: str, *, max_age: int | None = None) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_token,
        max_age=max_age if max_age is not None else settings.session_absolute_seconds,
        httponly=True,
        secure=settings.session_cookie_secure_effective,
        samesite=settings.session_cookie_samesite,  # type: ignore[arg-type]
        path="/",
    )


def clear_session_cookie(response) -> None:
    response.delete_cookie(key=settings.session_cookie_name, path="/")
