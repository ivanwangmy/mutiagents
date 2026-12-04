"""add per-case evaluation fields

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-12-04 22:00:00.000000

第六轮 S4：evaluation_records 增加逐用例评测字段（类别、模式、真实回答、
计划、工具轨迹、规则/独立模型评分、人工复核状态、版本集合与成本指标）。
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "f6a7b8c9d0e1"
down_revision = "e5f6a7b8c9d0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "evaluation_records", sa.Column("category", sa.String(length=32), nullable=True)
    )
    op.add_column(
        "evaluation_records", sa.Column("mode", sa.String(length=16), nullable=True)
    )
    op.add_column(
        "evaluation_records", sa.Column("actual_plan", sa.JSON(), nullable=True)
    )
    op.add_column(
        "evaluation_records", sa.Column("actual_output", sa.Text(), nullable=True)
    )
    op.add_column(
        "evaluation_records", sa.Column("tool_trace", sa.JSON(), nullable=True)
    )
    op.add_column(
        "evaluation_records", sa.Column("rule_scores", sa.JSON(), nullable=True)
    )
    op.add_column(
        "evaluation_records", sa.Column("judge_scores", sa.JSON(), nullable=True)
    )
    op.add_column(
        "evaluation_records",
        sa.Column(
            "review_status",
            sa.String(length=16),
            nullable=False,
            server_default="pending",
        ),
    )
    op.add_column(
        "evaluation_records", sa.Column("version_set", sa.JSON(), nullable=True)
    )
    op.add_column(
        "evaluation_records", sa.Column("model_name", sa.String(length=64), nullable=True)
    )
    op.add_column(
        "evaluation_records", sa.Column("latency_ms", sa.Integer(), nullable=True)
    )
    op.add_column(
        "evaluation_records",
        sa.Column("prompt_tokens", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "evaluation_records",
        sa.Column("completion_tokens", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index(
        "ix_evaluation_record_category",
        "evaluation_records",
        ["school_id", "category", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_evaluation_record_category", table_name="evaluation_records")
    for column in (
        "completion_tokens",
        "prompt_tokens",
        "latency_ms",
        "model_name",
        "version_set",
        "review_status",
        "judge_scores",
        "rule_scores",
        "tool_trace",
        "actual_output",
        "actual_plan",
        "mode",
        "category",
    ):
        op.drop_column("evaluation_records", column)
