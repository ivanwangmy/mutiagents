from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Index, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


def _uuid() -> str:
    return str(uuid.uuid4())


class Conversation(Base, TimestampMixin):
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    title: Mapped[str] = mapped_column(String(200), default="新课堂")
    selected_agent_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(16), default="active")
    # 创建者（当前登录用户），供各 Agent 按用户权限检索课程知识。
    # 可为空：历史会话与未登录创建的会话保持兼容。
    created_by: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    # 课程问答关联的课程。为空表示通用课堂对话，不采集学习事件。
    course_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("courses.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    # 实时课堂会话关联。为空表示非课堂对话。
    classroom_session_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("classroom_sessions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    # 对话用途：chat = 通用/课程问答；design = 教师课程设计讨论空间（仅创建者可见）。
    purpose: Mapped[str] = mapped_column(
        String(24), default="chat", nullable=False, index=True
    )
    # 自由讨论主题（如「个人学情分析」「课程知识讨论」）；课堂对话与旧会话可为空。
    topic: Mapped[str | None] = mapped_column(String(40), nullable=True)
    # 可见性（第二轮）：private / course / classroom。NULL（历史会话）按 private 处理。
    # 服务端所有会话读取端点必须据此过滤，防止私人自由讨论默认暴露给教师。
    visibility: Mapped[str | None] = mapped_column(
        String(16), nullable=True, index=True
    )


class ConversationParticipant(Base):
    __tablename__ = "conversation_participants"
    __table_args__ = (
        UniqueConstraint("conversation_id", "agent_id", name="uq_conversation_agent"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE")
    )
    agent_id: Mapped[str] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"))
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (Index("ix_messages_conversation_created", "conversation_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
    )
    task_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    sender_type: Mapped[str] = mapped_column(String(16), default="user")
    sender_agent_id: Mapped[str | None] = mapped_column(
        ForeignKey("agents.id", ondelete="SET NULL"), nullable=True
    )
    receiver_agent_id: Mapped[str | None] = mapped_column(
        ForeignKey("agents.id", ondelete="SET NULL"), nullable=True
    )
    message_type: Mapped[str] = mapped_column(String(24), default="message")
    content: Mapped[str] = mapped_column(Text, default="")
    reply_to_message_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    meta: Mapped[dict[str, Any]] = mapped_column("metadata", JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
