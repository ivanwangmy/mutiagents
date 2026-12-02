"""add conversation created_by

Revision ID: c7a3f1e2b908
Revises: b5e8f2a1c604
Create Date: 2026-11-29 22:00:00.000000
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "c7a3f1e2b908"
down_revision = "b5e8f2a1c604"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "conversations",
        sa.Column(
            "created_by",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_conversations_created_by", "conversations", ["created_by"])


def downgrade() -> None:
    op.drop_index("ix_conversations_created_by", table_name="conversations")
    op.drop_column("conversations", "created_by")
