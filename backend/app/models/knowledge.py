from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


def _uuid() -> str:
    return str(uuid.uuid4())


class KnowledgeSource(Base, TimestampMixin):
    __tablename__ = "knowledge_sources"
    __table_args__ = (
        UniqueConstraint("file_id", name="uq_knowledge_source_file"),
        UniqueConstraint(
            "curriculum_version_id", name="uq_knowledge_source_curriculum"
        ),
        Index(
            "ix_knowledge_source_scope",
            "school_id",
            "major_id",
            "review_status",
        ),
        Index("ix_knowledge_source_course", "course_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    school_id: Mapped[str] = mapped_column(
        ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False
    )
    major_id: Mapped[str] = mapped_column(
        ForeignKey("majors.id", ondelete="RESTRICT"), nullable=False
    )
    curriculum_version_id: Mapped[str | None] = mapped_column(
        ForeignKey("curriculum_versions.id", ondelete="RESTRICT"), nullable=True
    )
    course_id: Mapped[str | None] = mapped_column(
        ForeignKey("courses.id", ondelete="RESTRICT"), nullable=True
    )
    file_id: Mapped[str | None] = mapped_column(
        ForeignKey("files.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    source_type: Mapped[str] = mapped_column(String(24), nullable=False)
    source_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    review_status: Mapped[str] = mapped_column(
        String(16), default="pending", nullable=False
    )
    parse_status: Mapped[str] = mapped_column(
        String(16), default="parsed", nullable=False
    )
    parse_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    uploaded_by: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class KnowledgeChapter(Base):
    __tablename__ = "knowledge_chapters"
    __table_args__ = (
        UniqueConstraint("source_id", "ordinal", name="uq_knowledge_chapter_order"),
        Index("ix_knowledge_chapter_source", "source_id", "ordinal"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    source_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge_sources.id", ondelete="CASCADE"), nullable=False
    )
    course_id: Mapped[str | None] = mapped_column(
        ForeignKey("courses.id", ondelete="RESTRICT"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    page_from: Mapped[int | None] = mapped_column(Integer, nullable=True)
    page_to: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class KnowledgePoint(Base, TimestampMixin):
    __tablename__ = "knowledge_points"
    __table_args__ = (
        UniqueConstraint(
            "source_id", "chapter_id", "name", name="uq_knowledge_point"
        ),
        Index("ix_kp_course_chapter", "course_id", "chapter_id"),
        Index("ix_kp_scope", "school_id", "major_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    school_id: Mapped[str] = mapped_column(
        ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False
    )
    major_id: Mapped[str] = mapped_column(
        ForeignKey("majors.id", ondelete="RESTRICT"), nullable=False
    )
    # 培养方案课程尚未开课时允许 course_id 为空。
    course_id: Mapped[str | None] = mapped_column(
        ForeignKey("courses.id", ondelete="RESTRICT"), nullable=True
    )
    curriculum_course_id: Mapped[str | None] = mapped_column(
        ForeignKey("curriculum_courses.id", ondelete="RESTRICT"), nullable=True
    )
    source_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge_sources.id", ondelete="RESTRICT"), nullable=False
    )
    chapter_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge_chapters.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    definition: Mapped[str | None] = mapped_column(Text, nullable=True)
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    formulas: Mapped[list[Any]] = mapped_column(JSON, default=list)
    cases: Mapped[list[Any]] = mapped_column(JSON, default=list)
    misconceptions: Mapped[list[Any]] = mapped_column(JSON, default=list)
    source_page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # 教学难度/重要度 1-5；认知层级 remember/understand/apply/analyze/evaluate/create。
    # 仅由人工或管理端写入，未填写保持空，不以模型推断补全。
    difficulty: Mapped[int | None] = mapped_column(Integer, nullable=True)
    importance: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cognitive_level: Mapped[str | None] = mapped_column(String(16), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="draft", nullable=False)
    created_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class KnowledgeLink(Base):
    __tablename__ = "knowledge_links"
    __table_args__ = (
        UniqueConstraint(
            "from_point_id",
            "to_point_id",
            "relation_type",
            name="uq_knowledge_link",
        ),
        Index("ix_knowledge_link_to", "to_point_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    from_point_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="CASCADE"), nullable=False
    )
    to_point_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="CASCADE"), nullable=False
    )
    relation_type: Mapped[str] = mapped_column(String(24), nullable=False)
    evidence: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 关系可信度与适用范围：course 表示课程级关系，knowledge_point 表示知识点级。
    confidence: Mapped[float | None] = mapped_column(nullable=True)
    scope: Mapped[str] = mapped_column(
        String(24), default="knowledge_point", nullable=False
    )
    version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="candidate", nullable=False)
    created_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class KnowledgeChunk(Base):
    __tablename__ = "knowledge_chunks"
    __table_args__ = (
        Index("ix_chunk_course", "course_id"),
        Index("ix_chunk_source", "source_id", "chapter_id"),
        Index("ix_chunk_point", "knowledge_point_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    source_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge_sources.id", ondelete="CASCADE"), nullable=False
    )
    chapter_id: Mapped[str | None] = mapped_column(
        ForeignKey("knowledge_chapters.id", ondelete="CASCADE"), nullable=True
    )
    knowledge_point_id: Mapped[str | None] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="SET NULL"), nullable=True
    )
    course_id: Mapped[str | None] = mapped_column(
        ForeignKey("courses.id", ondelete="RESTRICT"), nullable=True
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chunk_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
