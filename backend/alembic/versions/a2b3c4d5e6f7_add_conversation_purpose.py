"""add conversation purpose for teacher design space

Revision ID: a2b3c4d5e6f7
Revises: f1a2b3c4d5e6
Create Date: 2026-11-30 12:00:00.000000
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "a2b3c4d5e6f7"
down_revision = "f1a2b3c4d5e6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "conversations",
        sa.Column(
            "purpose",
            sa.String(length=24),
            nullable=False,
            server_default="chat",
        ),
    )
    op.create_index(
        "ix_conversations_purpose",
        "conversations",
        ["purpose"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_conversations_purpose", table_name="conversations")
    op.drop_column("conversations", "purpose")
