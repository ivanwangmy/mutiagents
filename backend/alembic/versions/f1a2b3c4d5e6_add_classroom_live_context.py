"""add classroom live context

Revision ID: f1a2b3c4d5e6
Revises: e9f1a2b3c4d5
Create Date: 2026-11-30 00:00:00.000000
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "f1a2b3c4d5e6"
down_revision = "e9f1a2b3c4d5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 课堂会话：邀请码与对话关联
    op.add_column(
        "classroom_sessions",
        sa.Column("invite_code", sa.String(length=16), nullable=False),
    )
    op.create_unique_constraint(
        "uq_classroom_invite_code", "classroom_sessions", ["invite_code"]
    )
    op.add_column(
        "classroom_sessions",
        sa.Column("conversation_id", sa.String(length=36), nullable=True),
    )
    op.create_foreign_key(
        "fk_classroom_sessions_conversation",
        "classroom_sessions",
        "conversations",
        ["conversation_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # 对话：反向关联课堂会话
    op.add_column(
        "conversations",
        sa.Column("classroom_session_id", sa.String(length=36), nullable=True),
    )
    op.create_foreign_key(
        "fk_conversations_classroom_session",
        "conversations",
        "classroom_sessions",
        ["classroom_session_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_conversations_classroom_session_id",
        "conversations",
        ["classroom_session_id"],
        unique=False,
    )

    # 参与者：在线心跳
    op.add_column(
        "classroom_participants",
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
    )

    # 课堂实时事件（SSE 断线重放数据源）
    op.create_table(
        "classroom_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("classroom_session_id", sa.String(length=36), nullable=False),
        sa.Column("event_type", sa.String(length=48), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["classroom_session_id"],
            ["classroom_sessions.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_classroom_events_session",
        "classroom_events",
        ["classroom_session_id", "id"],
        unique=False,
    )

    # 任务执行：持久化课堂上下文快照（引用校验数据源）
    op.add_column(
        "task_executions",
        sa.Column("classroom_context", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("task_executions", "classroom_context")

    op.drop_index("ix_classroom_events_session", table_name="classroom_events")
    op.drop_table("classroom_events")

    op.drop_column("classroom_participants", "last_seen_at")

    op.drop_index(
        "ix_conversations_classroom_session_id", table_name="conversations"
    )
    op.drop_constraint(
        "fk_conversations_classroom_session", "conversations", type_="foreignkey"
    )
    op.drop_column("conversations", "classroom_session_id")

    op.drop_constraint(
        "fk_classroom_sessions_conversation",
        "classroom_sessions",
        type_="foreignkey",
    )
    op.drop_column("classroom_sessions", "conversation_id")
    op.drop_constraint(
        "uq_classroom_invite_code", "classroom_sessions", type_="unique"
    )
    op.drop_column("classroom_sessions", "invite_code")
