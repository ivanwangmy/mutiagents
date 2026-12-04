"""add evaluation records and capability version snapshots

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-12-04 21:00:00.000000

第五轮 S5：测试评估记录、失败归因与版本快照。
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "e5f6a7b8c9d0"
down_revision = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "capability_version_snapshots",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("school_id", sa.String(length=36), nullable=False),
        sa.Column("label", sa.String(length=120), nullable=False),
        sa.Column("snapshot_hash", sa.String(length=64), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            server_default="recorded",
        ),
        sa.Column("supersedes_id", sa.String(length=36), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(length=36), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["school_id"], ["schools.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_capability_snapshot_school",
        "capability_version_snapshots",
        ["school_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_capability_snapshot_hash",
        "capability_version_snapshots",
        ["snapshot_hash"],
        unique=False,
    )

    op.create_table(
        "evaluation_records",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("school_id", sa.String(length=36), nullable=False),
        sa.Column("course_id", sa.String(length=36), nullable=True),
        sa.Column("task_id", sa.String(length=36), nullable=True),
        sa.Column("conversation_id", sa.String(length=36), nullable=True),
        sa.Column("case_id", sa.String(length=64), nullable=False),
        sa.Column("case_title", sa.String(length=200), nullable=True),
        sa.Column(
            "source",
            sa.String(length=24),
            nullable=False,
            server_default="manual",
        ),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column(
            "passed", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column(
            "issue_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "failure_labels", sa.JSON(), nullable=False, server_default="[]"
        ),
        sa.Column("attribution", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column(
            "suggestions", sa.JSON(), nullable=False, server_default="[]"
        ),
        sa.Column("quality_report", sa.JSON(), nullable=True),
        sa.Column("case_payload", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("metrics", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("context", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("version_snapshot_id", sa.String(length=36), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(length=36), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["school_id"], ["schools.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["course_id"], ["courses.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["version_snapshot_id"],
            ["capability_version_snapshots.id"],
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_evaluation_record_school",
        "evaluation_records",
        ["school_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_evaluation_record_case",
        "evaluation_records",
        ["case_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_evaluation_record_status",
        "evaluation_records",
        ["school_id", "status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_evaluation_record_status", table_name="evaluation_records")
    op.drop_index("ix_evaluation_record_case", table_name="evaluation_records")
    op.drop_index("ix_evaluation_record_school", table_name="evaluation_records")
    op.drop_table("evaluation_records")
    op.drop_index(
        "ix_capability_snapshot_hash",
        table_name="capability_version_snapshots",
    )
    op.drop_index(
        "ix_capability_snapshot_school",
        table_name="capability_version_snapshots",
    )
    op.drop_table("capability_version_snapshots")
