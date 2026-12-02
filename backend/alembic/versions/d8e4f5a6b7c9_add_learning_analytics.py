"""add learning analytics

Revision ID: d8e4f5a6b7c9
Revises: c7a3f1e2b908
Create Date: 2026-11-29 23:30:00.000000
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "d8e4f5a6b7c9"
down_revision = "c7a3f1e2b908"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 对话归属课程后，学习事件才能按课程归集；通用课堂对话保持为空。
    op.add_column(
        "conversations",
        sa.Column(
            "course_id",
            sa.String(length=36),
            sa.ForeignKey("courses.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_conversations_course_id", "conversations", ["course_id"])

    op.create_table(
        "assessments",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("course_id", sa.String(length=36), nullable=False),
        sa.Column("type", sa.String(length=16), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("total_score", sa.Float(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.String(length=36), nullable=False),
        sa.Column("settings", sa.JSON(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["course_id"], ["courses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_assessments_course_type", "assessments", ["course_id", "type"], unique=False
    )
    op.create_index(
        "ix_assessments_course_status",
        "assessments",
        ["course_id", "status"],
        unique=False,
    )

    op.create_table(
        "assessment_results",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("assessment_id", sa.String(length=36), nullable=False),
        sa.Column("student_id", sa.String(length=36), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("max_score", sa.Float(), nullable=False),
        sa.Column("feedback", sa.Text(), nullable=True),
        sa.Column("detail", sa.JSON(), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["assessment_id"], ["assessments.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["student_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "assessment_id", "student_id", name="uq_assessment_result_student"
        ),
    )
    op.create_index(
        "ix_assessment_results_student",
        "assessment_results",
        ["student_id", "assessment_id"],
        unique=False,
    )

    op.add_column(
        "learning_events", sa.Column("assessment_id", sa.String(length=36), nullable=True)
    )
    op.add_column(
        "learning_events", sa.Column("discussion_id", sa.String(length=36), nullable=True)
    )
    op.add_column(
        "learning_events", sa.Column("task_id", sa.String(length=36), nullable=True)
    )
    op.create_foreign_key(
        "fk_learning_events_assessment_id",
        "learning_events",
        "assessments",
        ["assessment_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_le_assessment", "learning_events", ["assessment_id"], unique=False
    )
    op.create_index(
        "ix_le_discussion", "learning_events", ["discussion_id"], unique=False
    )

    op.create_table(
        "learning_access_logs",
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
        ),
        sa.Column("actor_id", sa.String(length=36), nullable=True),
        sa.Column("actor_role", sa.String(length=16), nullable=False),
        sa.Column("subject_student_id", sa.String(length=36), nullable=True),
        sa.Column("course_id", sa.String(length=36), nullable=True),
        sa.Column("scope", sa.String(length=16), nullable=False),
        sa.Column("purpose", sa.String(length=32), nullable=False),
        sa.Column("endpoint", sa.String(length=120), nullable=False),
        sa.Column("result_count", sa.Integer(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["subject_student_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["course_id"], ["courses.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_lal_course_time",
        "learning_access_logs",
        ["course_id", "occurred_at"],
        unique=False,
    )
    op.create_index(
        "ix_lal_actor_time",
        "learning_access_logs",
        ["actor_id", "occurred_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_lal_actor_time", table_name="learning_access_logs")
    op.drop_index("ix_lal_course_time", table_name="learning_access_logs")
    op.drop_table("learning_access_logs")

    op.drop_index("ix_le_discussion", table_name="learning_events")
    op.drop_index("ix_le_assessment", table_name="learning_events")
    op.drop_constraint(
        "fk_learning_events_assessment_id", "learning_events", type_="foreignkey"
    )
    op.drop_column("learning_events", "task_id")
    op.drop_column("learning_events", "discussion_id")
    op.drop_column("learning_events", "assessment_id")

    op.drop_index("ix_assessment_results_student", table_name="assessment_results")
    op.drop_table("assessment_results")

    op.drop_index("ix_assessments_course_status", table_name="assessments")
    op.drop_index("ix_assessments_course_type", table_name="assessments")
    op.drop_table("assessments")

    op.drop_index("ix_conversations_course_id", table_name="conversations")
    op.drop_column("conversations", "course_id")
