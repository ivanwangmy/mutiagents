from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class UserSession(Base):
    """服务端会话。表中只保存 Token 的 SHA-256 哈希，明文仅存在于浏览器 Cookie。"""

    __tablename__ = "user_sessions"
    __table_args__ = (
        Index("ix_user_sessions_user", "user_id", "revoked_at"),
        Index("ix_user_sessions_idle_expires", "idle_expires_at"),
        Index("ix_user_sessions_absolute_expires", "absolute_expires_at"),
    )

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    idle_expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    absolute_expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revoked_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ip_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ua_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)


class SystemBootstrapState(Base, TimestampMixin):
    """系统初始化状态（单行，id 固定为 1），保证首次管理员初始化只执行一次。"""

    __tablename__ = "system_bootstrap_state"
    __table_args__ = (CheckConstraint("id = 1", name="ck_bootstrap_singleton"),)

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, default=1, autoincrement=False
    )
    admin_initialized: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    admin_initialized_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    admin_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
