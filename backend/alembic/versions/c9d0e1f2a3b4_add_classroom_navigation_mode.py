"""add classroom navigation mode and per-student slide

Revision ID: c9d0e1f2a3b4
Revises: b3c4d5e6f7a8
Create Date: 2026-12-02 13:10:00.000000
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "c9d0e1f2a3b4"
down_revision = "b3c4d5e6f7a8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "classroom_sessions",
        sa.Column(
            "navigation_mode",
            sa.String(length=16),
            nullable=False,
            server_default="synchronized",
        ),
    )
    op.add_column(
        "classroom_participants",
        sa.Column("current_slide_index", sa.Integer(), nullable=True),
    )
    op.add_column(
        "task_executions",
        sa.Column("context_user_id", sa.String(length=36), nullable=True),
    )
    op.create_foreign_key(
        "fk_task_executions_context_user",
        "task_executions",
        "users",
        ["context_user_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_task_executions_context_user", "task_executions", type_="foreignkey")
    op.drop_column("task_executions", "context_user_id")
    op.drop_column("classroom_participants", "current_slide_index")
    op.drop_column("classroom_sessions", "navigation_mode")
