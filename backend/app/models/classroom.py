from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


def _uuid() -> str:
    return str(uuid.uuid4())


class ClassroomSession(Base, TimestampMixin):
    __tablename__ = "classroom_sessions"
    __table_args__ = (
        Index("ix_classroom_course_status", "course_id", "status"),
        CheckConstraint("current_slide_index >= 1", name="ck_classroom_slide_index"),
        UniqueConstraint("invite_code", name="uq_classroom_invite_code"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    school_id: Mapped[str] = mapped_column(
        ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False
    )
    course_id: Mapped[str] = mapped_column(
        ForeignKey("courses.id", ondelete="RESTRICT"), nullable=False
    )
    teacher_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    presentation_id: Mapped[str] = mapped_column(
        ForeignKey("presentations.id", ondelete="RESTRICT"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    invite_code: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), default="scheduled", nullable=False
    )
    # PPT 翻页方式：synchronized = 教师控制共享页码；independent = 学生可独立阅读。
    navigation_mode: Mapped[str] = mapped_column(
        String(16), default="synchronized", nullable=False
    )
    current_slide_index: Mapped[int] = mapped_column(
        Integer, default=1, nullable=False
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # 软删除时间：仅教师可软删自己创建的 ended/archived 课堂；
    # 软删只隐藏课堂本身，不级联消息 / Agent 输出 / 学情证据 / PPT。
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    conversation_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("conversations.id", ondelete="SET NULL"),
        nullable=True,
    )


class ClassroomParticipant(Base):
    __tablename__ = "classroom_participants"
    __table_args__ = (
        UniqueConstraint(
            "classroom_session_id", "user_id", name="uq_classroom_participant"
        ),
        Index("ix_classroom_participants_user", "user_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    classroom_session_id: Mapped[str] = mapped_column(
        ForeignKey("classroom_sessions.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(16), default="student", nullable=False)
    # 学生个人阅读页（仅自由翻页模式使用）；教师不使用该字段。
    current_slide_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    left_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class ClassroomEvent(Base):
    """课堂实时事件，持久化用于 SSE 断线重放（Last-Event-ID）。"""

    __tablename__ = "classroom_events"
    __table_args__ = (
        Index("ix_classroom_events_session", "classroom_session_id", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    classroom_session_id: Mapped[str] = mapped_column(
        ForeignKey("classroom_sessions.id", ondelete="CASCADE"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
