from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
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


class Course(Base, TimestampMixin):
    __tablename__ = "courses"
    __table_args__ = (
        UniqueConstraint(
            "school_id",
            "teacher_id",
            "curriculum_course_id",
            "term",
            "class_name",
            name="uq_course_offering",
        ),
        Index("ix_courses_teacher_status", "teacher_id", "status"),
        Index("ix_courses_major", "major_id", "term"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    school_id: Mapped[str | None] = mapped_column(
        ForeignKey("schools.id", ondelete="RESTRICT"), nullable=True
    )
    major_id: Mapped[str | None] = mapped_column(
        ForeignKey("majors.id", ondelete="RESTRICT"), nullable=True
    )
    curriculum_version_id: Mapped[str | None] = mapped_column(
        ForeignKey("curriculum_versions.id", ondelete="RESTRICT"), nullable=True
    )
    curriculum_course_id: Mapped[str | None] = mapped_column(
        ForeignKey("curriculum_courses.id", ondelete="RESTRICT"), nullable=True
    )
    teacher_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    term: Mapped[str] = mapped_column(String(24), nullable=False)
    class_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="draft", nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class CourseMember(Base):
    __tablename__ = "course_members"
    __table_args__ = (
        UniqueConstraint("course_id", "user_id", name="uq_course_member"),
        Index("ix_members_user", "user_id", "left_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    course_id: Mapped[str] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    member_role: Mapped[str] = mapped_column(
        String(16), default="student", nullable=False
    )
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    left_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class CourseInvitation(Base, TimestampMixin):
    __tablename__ = "course_invitations"
    __table_args__ = (
        UniqueConstraint("code_hash", name="uq_invitation_hash"),
        Index("ix_invitations_course_status", "course_id", "status"),
        CheckConstraint(
            "valid_days BETWEEN 1 AND 30", name="ck_invitation_valid_days"
        ),
        CheckConstraint("max_uses BETWEEN 1 AND 500", name="ck_invitation_max_uses"),
        CheckConstraint("used_count >= 0", name="ck_invitation_used_count"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    course_id: Mapped[str] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), nullable=False
    )
    code_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    code_prefix: Mapped[str] = mapped_column(String(8), nullable=False)
    valid_days: Mapped[int] = mapped_column(Integer, default=7, nullable=False)
    max_uses: Mapped[int] = mapped_column(Integer, default=100, nullable=False)
    used_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)
    created_by: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
