"""add learning analytics foundation (round 2)

Revision ID: b1c2d3e4f5a6
Revises: a7b8c9d0e1f2
Create Date: 2026-12-15 00:22:00.000000

## 背景

学情分析系统第二轮：统一学习数据底座。基于第一轮设计与现有 learning v1
（learning_events / knowledge_evidence / assessment*），补齐四类缺口：

1. 消息层归属：新增 message_learning_context 伴随表，写入时快照
   student_id / course_id / classroom_session_id / slide_index / visibility，
   避免运行时多跳软关联；不改 messages 核心写路径。
2. 证据分层：knowledge_evidence 扩展 evidence_layer / learning_signal /
   evidence_quality / source_type / source_message_id / assistance_context /
   analysis_version；learning_events 扩展 slide_index / source_kind。
3. 知识状态与结果：新增 student_concept_states、evidence_concept_links、
   analytics_snapshots、learning_recommendations。
4. 隐私隔离：conversations 新增 visibility（private/course/classroom）。

## 安全约束

- 只新增表与可空列，不删除任何历史表/列/数据。
- 所有新表用 String(36) UUID 主键、timezone aware 时间、JSON 列，沿用现有规范。
- 外键：school 用 RESTRICT；业务归属 course/user 按语义 SET NULL 或 CASCADE；
  证据类引用源用 SET NULL，保证源删除不毁证据。
- downgrade 顺序与 upgrade 相反，全部可逆。
- 历史 visibility 回填不在本迁移执行（需人工确认规则），默认 NULL 视为 private。
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "b1c2d4e5f6a7"
down_revision = "a7b8c9d0e1f2"
branch_labels = None
depends_on = None


def _now() -> sa.Column:
    return sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False)


def upgrade() -> None:
    # ---------- 1. 扩展现有表（全部可空，带默认值，不覆盖历史） ----------
    op.add_column(
        "conversations",
        sa.Column("visibility", sa.String(length=16), nullable=True),
    )
    op.create_index("ix_conversations_visibility", "conversations", ["visibility"], unique=False)

    op.add_column("learning_events", sa.Column("slide_index", sa.Integer(), nullable=True))
    op.add_column(
        "learning_events",
        sa.Column("source_kind", sa.String(length=16), nullable=True),
    )

    op.add_column(
        "knowledge_evidence",
        sa.Column("evidence_layer", sa.String(length=16), nullable=True),
    )
    op.add_column(
        "knowledge_evidence",
        sa.Column("learning_signal", sa.String(length=32), nullable=True),
    )
    op.add_column(
        "knowledge_evidence",
        sa.Column("evidence_quality", sa.String(length=16), nullable=True),
    )
    op.add_column(
        "knowledge_evidence",
        sa.Column("source_type", sa.String(length=24), nullable=True),
    )
    op.add_column(
        "knowledge_evidence",
        sa.Column("analysis_version", sa.String(length=32), nullable=True),
    )
    # assistance_context 用独立名，避免与既有列冲突
    op.add_column(
        "knowledge_evidence",
        sa.Column("assistance_context", sa.String(length=16), nullable=True),
    )
    op.add_column(
        "knowledge_evidence",
        sa.Column(
            "source_message_id",
            sa.String(length=36),
            sa.ForeignKey("messages.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )

    # ---------- 2. 消息归属伴随表 ----------
    op.create_table(
        "message_learning_context",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column(
            "message_id",
            sa.String(length=36),
            sa.ForeignKey("messages.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "student_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "course_id",
            sa.String(length=36),
            sa.ForeignKey("courses.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "classroom_session_id",
            sa.String(length=36),
            sa.ForeignKey("classroom_sessions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("slide_index", sa.Integer(), nullable=True),
        sa.Column("sender_kind", sa.String(length=16), nullable=False),
        sa.Column("conversation_visibility", sa.String(length=16), nullable=True),
        sa.Column("source_kind", sa.String(length=16), nullable=True),
        _now(),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("message_id", name="uq_message_learning_context_message"),
    )
    op.create_index(
        "ix_mlc_student_course", "message_learning_context", ["student_id", "course_id"], unique=False
    )
    op.create_index(
        "ix_mlc_classroom", "message_learning_context", ["classroom_session_id"], unique=False
    )

    # ---------- 3. 证据—知识点关联 ----------
    op.create_table(
        "evidence_concept_links",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column(
            "evidence_id",
            sa.String(length=36),
            sa.ForeignKey("knowledge_evidence.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "knowledge_point_id",
            sa.String(length=36),
            sa.ForeignKey("knowledge_points.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("match_type", sa.String(length=16), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="0"),
        _now(),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("evidence_id", "knowledge_point_id", name="uq_evidence_concept"),
    )
    op.create_index(
        "ix_ecl_point", "evidence_concept_links", ["knowledge_point_id"], unique=False
    )

    # ---------- 4. 学生知识点状态 ----------
    op.create_table(
        "student_concept_states",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("student_id", sa.String(length=36), nullable=False),
        sa.Column("course_id", sa.String(length=36), nullable=False),
        sa.Column(
            "knowledge_point_id",
            sa.String(length=36),
            sa.ForeignKey("knowledge_points.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("mastery_level", sa.String(length=16), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="0"),
        sa.Column("evidence_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("positive_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("negative_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("independent_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_evidence_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_analyzed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("analysis_version", sa.String(length=32), nullable=True),
        sa.Column("state_reason", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["student_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["course_id"], ["courses.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "student_id", "course_id", "knowledge_point_id", name="uq_student_concept_state"
        ),
    )
    op.create_index("ix_scs_course_point", "student_concept_states", ["course_id", "knowledge_point_id"], unique=False)
    op.create_index("ix_scs_student", "student_concept_states", ["student_id", "course_id"], unique=False)

    # ---------- 5. 学情分析快照 ----------
    op.create_table(
        "analytics_snapshots",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("scope", sa.String(length=16), nullable=False),
        sa.Column("student_id", sa.String(length=36), nullable=True),
        sa.Column("course_id", sa.String(length=36), nullable=False),
        sa.Column("conclusion_text", sa.Text(), nullable=True),
        sa.Column("evidence_ids", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("concept_ids", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("student_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("evidence_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("coverage_rate", sa.Float(), nullable=False, server_default="0"),
        sa.Column("main_error_types", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("source_classrooms", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("source_activities", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("generated_at", sa.DateTime(timezone=True)),
        sa.Column("analysis_version", sa.String(length=32), nullable=True),
        sa.Column("prompt_version", sa.String(length=32), nullable=True),
        sa.Column("model_version", sa.String(length=32), nullable=True),
        sa.Column("data_insufficient", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["student_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["course_id"], ["courses.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_snap_scope_course_time", "analytics_snapshots", ["scope", "course_id", "generated_at"], unique=False)
    op.create_index("ix_snap_student", "analytics_snapshots", ["student_id", "generated_at"], unique=False)

    # ---------- 6. 学习建议 ----------
    op.create_table(
        "learning_recommendations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("scope", sa.String(length=16), nullable=False),
        sa.Column("student_id", sa.String(length=36), nullable=True),
        sa.Column("course_id", sa.String(length=36), nullable=False),
        sa.Column(
            "snapshot_id",
            sa.String(length=36),
            sa.ForeignKey("analytics_snapshots.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("evidence_ids", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("generated_at", sa.DateTime(timezone=True)),
        sa.Column("analysis_version", sa.String(length=32), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["student_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["course_id"], ["courses.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_rec_scope_course", "learning_recommendations", ["scope", "course_id"], unique=False)
    op.create_index("ix_rec_student", "learning_recommendations", ["student_id", "generated_at"], unique=False)


def downgrade() -> None:
    op.drop_table("learning_recommendations")
    op.drop_table("analytics_snapshots")
    op.drop_table("student_concept_states")
    op.drop_table("evidence_concept_links")
    op.drop_table("message_learning_context")

    op.drop_column("knowledge_evidence", "source_message_id")
    op.drop_column("knowledge_evidence", "assistance_context")
    op.drop_column("knowledge_evidence", "analysis_version")
    op.drop_column("knowledge_evidence", "source_type")
    op.drop_column("knowledge_evidence", "evidence_quality")
    op.drop_column("knowledge_evidence", "learning_signal")
    op.drop_column("knowledge_evidence", "evidence_layer")

    op.drop_column("learning_events", "source_kind")
    op.drop_column("learning_events", "slide_index")

    op.drop_index("ix_conversations_visibility", "conversations")
    op.drop_column("conversations", "visibility")
