"""add teaching experience lifecycle fields

Revision ID: d4e5f6a7b8c9
Revises: b8c1d4e7f2a9
Create Date: 2026-12-04 20:00:00.000000

第五轮 S4：教学经验库结构化字段、生命周期状态与验证记录。
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "d4e5f6a7b8c9"
down_revision = "b8c1d4e7f2a9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("teaching_experiences") as batch_op:
        batch_op.add_column(sa.Column("problem_pattern", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("possible_cause", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "recommended_strategies",
                sa.JSON(),
                nullable=False,
                server_default="[]",
            )
        )
        batch_op.add_column(
            sa.Column(
                "recommended_agents",
                sa.JSON(),
                nullable=False,
                server_default="[]",
            )
        )
        batch_op.add_column(
            sa.Column("verification_method", sa.Text(), nullable=True)
        )
        batch_op.add_column(
            sa.Column("source_case_id", sa.String(length=64), nullable=True)
        )
        batch_op.add_column(
            sa.Column(
                "validation_count",
                sa.Integer(),
                nullable=False,
                server_default="0",
            )
        )
        batch_op.add_column(
            sa.Column(
                "scope",
                sa.String(length=24),
                nullable=False,
                server_default="knowledge_point",
            )
        )
        batch_op.add_column(
            sa.Column(
                "version",
                sa.String(length=40),
                nullable=False,
                server_default="v1",
            )
        )
        batch_op.add_column(
            sa.Column("supersedes_id", sa.String(length=36), nullable=True)
        )
        batch_op.add_column(
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.add_column(
            sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.add_column(
            sa.Column("deprecated_reason", sa.Text(), nullable=True)
        )
        batch_op.create_index(
            "ix_teaching_experience_status_expiry",
            ["school_id", "status", "expires_at"],
            unique=False,
        )

    op.create_table(
        "teaching_experience_validations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("school_id", sa.String(length=36), nullable=False),
        sa.Column("experience_id", sa.String(length=36), nullable=False),
        sa.Column("case_id", sa.String(length=64), nullable=False),
        sa.Column("passed", sa.Boolean(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("verified_by", sa.String(length=36), nullable=True),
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
            ["experience_id"], ["teaching_experiences.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["verified_by"], ["users.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "experience_id", "case_id", name="uq_teaching_experience_case"
        ),
    )
    op.create_index(
        "ix_teaching_experience_validation_exp",
        "teaching_experience_validations",
        ["experience_id", "created_at"],
        unique=False,
    )

    # 历史经验按关联对象回填适用范围，不改变原有状态。
    op.execute(
        "UPDATE teaching_experiences SET scope = CASE "
        "WHEN knowledge_point_id IS NOT NULL THEN 'knowledge_point' "
        "WHEN course_id IS NOT NULL THEN 'course' "
        "ELSE 'global' END"
    )


def downgrade() -> None:
    op.drop_index(
        "ix_teaching_experience_validation_exp",
        table_name="teaching_experience_validations",
    )
    op.drop_table("teaching_experience_validations")
    with op.batch_alter_table("teaching_experiences") as batch_op:
        batch_op.drop_index("ix_teaching_experience_status_expiry")
        batch_op.drop_column("deprecated_reason")
        batch_op.drop_column("last_verified_at")
        batch_op.drop_column("expires_at")
        batch_op.drop_column("supersedes_id")
        batch_op.drop_column("version")
        batch_op.drop_column("scope")
        batch_op.drop_column("validation_count")
        batch_op.drop_column("source_case_id")
        batch_op.drop_column("verification_method")
        batch_op.drop_column("recommended_agents")
        batch_op.drop_column("recommended_strategies")
        batch_op.drop_column("possible_cause")
        batch_op.drop_column("problem_pattern")
