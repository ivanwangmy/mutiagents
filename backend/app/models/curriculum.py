from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


def _uuid() -> str:
    return str(uuid.uuid4())


class CurriculumVersion(Base, TimestampMixin):
    __tablename__ = "curriculum_versions"
    __table_args__ = (
        UniqueConstraint(
            "major_id", "version_code", name="uq_curriculum_major_version"
        ),
        Index("ix_curriculum_status", "major_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    school_id: Mapped[str] = mapped_column(
        ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False
    )
    major_id: Mapped[str] = mapped_column(
        ForeignKey("majors.id", ondelete="RESTRICT"), nullable=False
    )
    version_code: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    total_credits: Mapped[Decimal | None] = mapped_column(Numeric(5, 1), nullable=True)
    duration_years: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    degree: Mapped[str | None] = mapped_column(String(40), nullable=True)
    objectives: Mapped[str | None] = mapped_column(Text, nullable=True)
    graduation_requirements: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 原始文件永久保留；原件删除时仅置空引用
    source_file_id: Mapped[str | None] = mapped_column(
        ForeignKey("files.id", ondelete="SET NULL"), nullable=True
    )
    # 解析状态与人工审核状态分离：none/parsing/parsed/failed
    parse_status: Mapped[str] = mapped_column(
        String(16), default="none", nullable=False
    )
    parse_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    parse_warnings: Mapped[list[Any]] = mapped_column(JSON, default=list)
    # draft/pending_review/published/archived
    status: Mapped[str] = mapped_column(String(24), default="draft", nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    published_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class CurriculumCourse(Base, TimestampMixin):
    __tablename__ = "curriculum_courses"
    __table_args__ = (
        UniqueConstraint(
            "curriculum_version_id", "name", name="uq_curriculum_course"
        ),
        Index("ix_cc_version_category", "curriculum_version_id", "category"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    curriculum_version_id: Mapped[str] = mapped_column(
        ForeignKey("curriculum_versions.id", ondelete="CASCADE"), nullable=False
    )
    course_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    credits: Mapped[Decimal | None] = mapped_column(Numeric(4, 1), nullable=True)
    total_hours: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    theory_hours: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    lab_hours: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    computer_hours: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    practice_hours: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    suggested_term: Mapped[str | None] = mapped_column(String(16), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 审核状态：pending（待确认）/parsed（解析未审核）/confirmed（已确认）
    status: Mapped[str] = mapped_column(String(16), default="parsed", nullable=False)
    # 原件中无法识别或存在歧义的字段名，前端必须提示“待确认”
    uncertain_fields: Mapped[list[Any]] = mapped_column(JSON, default=list)
    # 溯源信息：原文片段/所在页码/所在工作表行
    source_evidence: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    source_page: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)


class CurriculumPrerequisite(Base):
    __tablename__ = "curriculum_prerequisites"
    __table_args__ = (
        UniqueConstraint(
            "curriculum_course_id",
            "prerequisite_course_id",
            name="uq_prereq",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    curriculum_course_id: Mapped[str] = mapped_column(
        ForeignKey("curriculum_courses.id", ondelete="CASCADE"), nullable=False
    )
    prerequisite_course_id: Mapped[str] = mapped_column(
        ForeignKey("curriculum_courses.id", ondelete="CASCADE"), nullable=False
    )
    source: Mapped[str] = mapped_column(String(16), default="parsed", nullable=False)
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # 先修关系审核：解析结果默认 candidate，培养方案发布时统一转为 approved；
    # 未审核关系不得作为确定事实进入 Agent 上下文。
    status: Mapped[str] = mapped_column(String(16), default="candidate", nullable=False)
    confidence: Mapped[float | None] = mapped_column(nullable=True)
    evidence: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=datetime.utcnow
    )
