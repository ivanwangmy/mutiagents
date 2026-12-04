"""add task quality report

Revision ID: b8c1d4e7f2a9
Revises: f3a1c9d2e8b4
Create Date: 2026-12-04 18:00:00.000000

第四轮：任务级教学质量检查报告（仅规则检查结果，不含思维链）。
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "b8c1d4e7f2a9"
down_revision = "f3a1c9d2e8b4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "task_executions",
        sa.Column("quality_report", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("task_executions", "quality_report")
