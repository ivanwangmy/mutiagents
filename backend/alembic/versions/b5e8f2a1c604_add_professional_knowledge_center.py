"""add professional knowledge center

Revision ID: b5e8f2a1c604
Revises: a1c4b7e9f210
Create Date: 2026-11-29 20:10:00.000000
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "b5e8f2a1c604"
down_revision = "a1c4b7e9f210"
branch_labels = None
depends_on = None


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "knowledge_sources",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("school_id", sa.String(length=36), sa.ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("major_id", sa.String(length=36), sa.ForeignKey("majors.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("curriculum_version_id", sa.String(length=36), sa.ForeignKey("curriculum_versions.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("course_id", sa.String(length=36), sa.ForeignKey("courses.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("file_id", sa.String(length=36), sa.ForeignKey("files.id", ondelete="SET NULL"), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("source_type", sa.String(length=24), nullable=False),
        sa.Column("source_version", sa.String(length=40), nullable=True),
        sa.Column("review_status", sa.String(length=16), nullable=False, server_default="pending"),
        sa.Column("parse_status", sa.String(length=16), nullable=False, server_default="parsed"),
        sa.Column("parse_error", sa.Text(), nullable=True),
        sa.Column("reviewed_by", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("uploaded_by", sa.String(length=36), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.UniqueConstraint("file_id", name="uq_knowledge_source_file"),
        sa.UniqueConstraint("curriculum_version_id", name="uq_knowledge_source_curriculum"),
    )
    op.create_index("ix_knowledge_source_scope", "knowledge_sources", ["school_id", "major_id", "review_status"])
    op.create_index("ix_knowledge_source_course", "knowledge_sources", ["course_id"])

    op.create_table(
        "knowledge_chapters",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("source_id", sa.String(length=36), sa.ForeignKey("knowledge_sources.id", ondelete="CASCADE"), nullable=False),
        sa.Column("course_id", sa.String(length=36), sa.ForeignKey("courses.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("page_from", sa.Integer(), nullable=True),
        sa.Column("page_to", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("source_id", "ordinal", name="uq_knowledge_chapter_order"),
    )
    op.create_index("ix_knowledge_chapter_source", "knowledge_chapters", ["source_id", "ordinal"])

    op.create_table(
        "knowledge_points",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("school_id", sa.String(length=36), sa.ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("major_id", sa.String(length=36), sa.ForeignKey("majors.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("course_id", sa.String(length=36), sa.ForeignKey("courses.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("curriculum_course_id", sa.String(length=36), sa.ForeignKey("curriculum_courses.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("source_id", sa.String(length=36), sa.ForeignKey("knowledge_sources.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("chapter_id", sa.String(length=36), sa.ForeignKey("knowledge_chapters.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("definition", sa.Text(), nullable=True),
        sa.Column("content", sa.Text(), nullable=True),
        sa.Column("formulas", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("cases", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("misconceptions", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("source_page", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="draft"),
        sa.Column("created_by", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewed_by", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.UniqueConstraint("source_id", "chapter_id", "name", name="uq_knowledge_point"),
    )
    op.create_index("ix_kp_course_chapter", "knowledge_points", ["course_id", "chapter_id"])
    op.create_index("ix_kp_scope", "knowledge_points", ["school_id", "major_id", "status"])

    op.create_table(
        "knowledge_links",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("from_point_id", sa.String(length=36), sa.ForeignKey("knowledge_points.id", ondelete="CASCADE"), nullable=False),
        sa.Column("to_point_id", sa.String(length=36), sa.ForeignKey("knowledge_points.id", ondelete="CASCADE"), nullable=False),
        sa.Column("relation_type", sa.String(length=24), nullable=False),
        sa.Column("evidence", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="candidate"),
        sa.Column("created_by", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewed_by", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("from_point_id", "to_point_id", "relation_type", name="uq_knowledge_link"),
    )
    op.create_index("ix_knowledge_link_to", "knowledge_links", ["to_point_id", "status"])

    op.create_table(
        "knowledge_chunks",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("source_id", sa.String(length=36), sa.ForeignKey("knowledge_sources.id", ondelete="CASCADE"), nullable=False),
        sa.Column("chapter_id", sa.String(length=36), sa.ForeignKey("knowledge_chapters.id", ondelete="CASCADE"), nullable=True),
        sa.Column("knowledge_point_id", sa.String(length=36), sa.ForeignKey("knowledge_points.id", ondelete="SET NULL"), nullable=True),
        sa.Column("course_id", sa.String(length=36), sa.ForeignKey("courses.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("page", sa.Integer(), nullable=True),
        sa.Column("chunk_index", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_chunk_course", "knowledge_chunks", ["course_id"])
    op.create_index("ix_chunk_source", "knowledge_chunks", ["source_id", "chapter_id"])
    op.create_index("ix_chunk_point", "knowledge_chunks", ["knowledge_point_id"])

    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "CREATE INDEX ix_chunk_fts ON knowledge_chunks "
            "USING gin (to_tsvector('simple', content))"
        )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP INDEX IF EXISTS ix_chunk_fts")
    op.drop_table("knowledge_chunks")
    op.drop_table("knowledge_links")
    op.drop_table("knowledge_points")
    op.drop_table("knowledge_chapters")
    op.drop_table("knowledge_sources")
