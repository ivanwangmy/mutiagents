"""add teaching knowledge infrastructure

Revision ID: f3a1c9d2e8b4
Revises: c9d0e1f2a3b4
Create Date: 2026-12-04 10:00:00.000000

第三轮：课程画像、知识掌握证据、教学偏好/经验，以及知识点与先修关系的
审核/可信度字段。迁移同时把已有培养方案知识点回填到实际开课课程。
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "f3a1c9d2e8b4"
down_revision = "c9d0e1f2a3b4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 知识点：教学难度/重要度/认知层级（允许为空，不做模型推断）
    op.add_column(
        "knowledge_points", sa.Column("difficulty", sa.Integer(), nullable=True)
    )
    op.add_column(
        "knowledge_points", sa.Column("importance", sa.Integer(), nullable=True)
    )
    op.add_column(
        "knowledge_points",
        sa.Column("cognitive_level", sa.String(length=16), nullable=True),
    )

    # 知识关系：可信度、作用范围与适用版本
    op.add_column(
        "knowledge_links", sa.Column("confidence", sa.Float(), nullable=True)
    )
    op.add_column(
        "knowledge_links",
        sa.Column(
            "scope",
            sa.String(length=24),
            nullable=False,
            server_default="knowledge_point",
        ),
    )
    op.add_column(
        "knowledge_links", sa.Column("version", sa.String(length=40), nullable=True)
    )

    # 先修关系审核字段
    with op.batch_alter_table("curriculum_prerequisites") as batch_op:
        batch_op.add_column(
            sa.Column(
                "status",
                sa.String(length=16),
                nullable=False,
                server_default="candidate",
            )
        )
        batch_op.add_column(sa.Column("confidence", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("evidence", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("reviewed_by", sa.String(length=36), nullable=True))
        batch_op.add_column(
            sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.create_foreign_key(
            "fk_curriculum_prerequisite_reviewed_by",
            "users",
            ["reviewed_by"],
            ["id"],
            ondelete="SET NULL",
        )

    # 任务：教学上下文与教学计划快照
    op.add_column(
        "task_executions", sa.Column("teaching_context", sa.JSON(), nullable=True)
    )
    op.add_column(
        "task_executions", sa.Column("teaching_plan", sa.JSON(), nullable=True)
    )

    op.create_table(
        "course_profiles",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("school_id", sa.String(length=36), nullable=False),
        sa.Column("major_id", sa.String(length=36), nullable=False),
        sa.Column("curriculum_version_id", sa.String(length=36), nullable=False),
        sa.Column("curriculum_course_id", sa.String(length=36), nullable=False),
        sa.Column("course_id", sa.String(length=36), nullable=True),
        sa.Column("course_type", sa.String(length=24), nullable=True),
        sa.Column("positioning", sa.Text(), nullable=True),
        sa.Column("objectives", sa.JSON(), nullable=False),
        sa.Column("core_domains", sa.JSON(), nullable=False),
        sa.Column("key_points", sa.JSON(), nullable=False),
        sa.Column("difficult_points", sa.JSON(), nullable=False),
        sa.Column("teaching_methods", sa.JSON(), nullable=False),
        sa.Column("practice_level", sa.String(length=16), nullable=True),
        sa.Column("assessment_methods", sa.JSON(), nullable=False),
        sa.Column("follow_up_course_ids", sa.JSON(), nullable=False),
        sa.Column("source_evidence", sa.JSON(), nullable=False),
        sa.Column("completeness", sa.Float(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("updated_by", sa.String(length=36), nullable=True),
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
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["major_id"], ["majors.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["curriculum_version_id"], ["curriculum_versions.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["curriculum_course_id"], ["curriculum_courses.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["course_id"], ["courses.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "curriculum_course_id", name="uq_course_profile_curriculum_course"
        ),
    )
    op.create_index(
        "ix_course_profile_version",
        "course_profiles",
        ["curriculum_version_id"],
        unique=False,
    )
    op.create_index(
        "ix_course_profile_scope",
        "course_profiles",
        ["school_id", "major_id", "status"],
        unique=False,
    )
    op.create_index(
        "ix_course_profile_course", "course_profiles", ["course_id"], unique=False
    )

    op.create_table(
        "knowledge_evidence",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("school_id", sa.String(length=36), nullable=False),
        sa.Column("student_id", sa.String(length=36), nullable=False),
        sa.Column("course_id", sa.String(length=36), nullable=False),
        sa.Column("knowledge_point_id", sa.String(length=36), nullable=True),
        sa.Column("evidence_type", sa.String(length=16), nullable=False),
        sa.Column("correct", sa.Boolean(), nullable=True),
        sa.Column("score_ratio", sa.Float(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("source_table", sa.String(length=32), nullable=False),
        sa.Column("source_id", sa.String(length=64), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("detail", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["student_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["course_id"], ["courses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["knowledge_point_id"], ["knowledge_points.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "source_table",
            "source_id",
            "knowledge_point_id",
            name="uq_knowledge_evidence_source",
        ),
    )
    op.create_index(
        "ix_knowledge_evidence_student",
        "knowledge_evidence",
        ["student_id", "course_id", "occurred_at"],
        unique=False,
    )
    op.create_index(
        "ix_knowledge_evidence_point",
        "knowledge_evidence",
        ["knowledge_point_id", "occurred_at"],
        unique=False,
    )

    op.create_table(
        "learner_preferences",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("school_id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("course_id", sa.String(length=36), nullable=True),
        sa.Column("style", sa.String(length=24), nullable=False),
        sa.Column("preferences", sa.JSON(), nullable=False),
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
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["course_id"], ["courses.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "course_id", name="uq_learner_preference"),
    )
    op.create_index(
        "ix_learner_preference_user", "learner_preferences", ["user_id"], unique=False
    )

    op.create_table(
        "teaching_experiences",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("school_id", sa.String(length=36), nullable=False),
        sa.Column("course_id", sa.String(length=36), nullable=True),
        sa.Column("knowledge_point_id", sa.String(length=36), nullable=True),
        sa.Column("agent_id", sa.String(length=32), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("trigger_conditions", sa.JSON(), nullable=False),
        sa.Column("evidence", sa.Text(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("source_task_id", sa.String(length=36), nullable=True),
        sa.Column("created_by", sa.String(length=36), nullable=True),
        sa.Column("reviewed_by", sa.String(length=36), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["course_id"], ["courses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["knowledge_point_id"], ["knowledge_points.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_teaching_experience_course",
        "teaching_experiences",
        ["course_id", "status"],
        unique=False,
    )
    op.create_index(
        "ix_teaching_experience_point",
        "teaching_experiences",
        ["knowledge_point_id", "status"],
        unique=False,
    )

    # 历史数据：课程级先修来自已确认并发布的培养方案，迁移时视为已审核；
    # 可信度按来源区分，手工关系高于原件解析。
    op.execute(
        "UPDATE curriculum_prerequisites "
        "SET status = 'approved', "
        "confidence = CASE WHEN source = 'manual' THEN 0.9 ELSE 0.6 END "
        "WHERE status = 'candidate'"
    )
    op.execute(
        "UPDATE knowledge_links SET scope = 'course', confidence = 0.6 "
        "WHERE relation_type IN ('prerequisite', 'successor') "
        "AND (confidence IS NULL OR confidence = 0)"
    )

    # 知识点回填实际开课：同一培养方案课程可能对应多个开课，取最早创建的一条。
    op.execute(
        "UPDATE knowledge_points "
        "SET course_id = ("
        "  SELECT courses.id FROM courses "
        "  WHERE courses.curriculum_course_id = knowledge_points.curriculum_course_id "
        "  AND courses.deleted_at IS NULL "
        "  ORDER BY courses.created_at ASC LIMIT 1"
        ") "
        "WHERE course_id IS NULL AND curriculum_course_id IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_index("ix_teaching_experience_point", table_name="teaching_experiences")
    op.drop_index("ix_teaching_experience_course", table_name="teaching_experiences")
    op.drop_table("teaching_experiences")

    op.drop_index("ix_learner_preference_user", table_name="learner_preferences")
    op.drop_table("learner_preferences")

    op.drop_index("ix_knowledge_evidence_point", table_name="knowledge_evidence")
    op.drop_index("ix_knowledge_evidence_student", table_name="knowledge_evidence")
    op.drop_table("knowledge_evidence")

    op.drop_index("ix_course_profile_course", table_name="course_profiles")
    op.drop_index("ix_course_profile_scope", table_name="course_profiles")
    op.drop_index("ix_course_profile_version", table_name="course_profiles")
    op.drop_table("course_profiles")

    op.drop_column("task_executions", "teaching_plan")
    op.drop_column("task_executions", "teaching_context")

    with op.batch_alter_table("curriculum_prerequisites") as batch_op:
        batch_op.drop_constraint(
            "fk_curriculum_prerequisite_reviewed_by", type_="foreignkey"
        )
        batch_op.drop_column("reviewed_at")
        batch_op.drop_column("reviewed_by")
        batch_op.drop_column("evidence")
        batch_op.drop_column("confidence")
        batch_op.drop_column("status")

    op.drop_column("knowledge_links", "version")
    op.drop_column("knowledge_links", "scope")
    op.drop_column("knowledge_links", "confidence")

    op.drop_column("knowledge_points", "cognitive_level")
    op.drop_column("knowledge_points", "importance")
    op.drop_column("knowledge_points", "difficulty")
