"""学情分析底座模型（第二轮）。

对应迁移 b1c2d4e5f6a7。全部为增量新增表，与既有 learning v1
（LearningEvent / KnowledgeEvidence / Assessment*）并存，共用 course_id+student_id。
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _uuid() -> str:
    return str(uuid.uuid4())


class MessageLearningContext(Base):
    """消息归属快照：写入消息时由后端一次性解析归属，避免运行时多跳软关联。"""

    __tablename__ = "message_learning_context"
    __table_args__ = (
        UniqueConstraint("message_id", name="uq_message_learning_context_message"),
        Index("ix_mlc_student_course", "student_id", "course_id"),
        Index("ix_mlc_classroom", "classroom_session_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    message_id: Mapped[str] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), nullable=False
    )
    student_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    course_id: Mapped[str | None] = mapped_column(
        ForeignKey("courses.id", ondelete="SET NULL"), nullable=True
    )
    classroom_session_id: Mapped[str | None] = mapped_column(
        ForeignKey("classroom_sessions.id", ondelete="SET NULL"), nullable=True
    )
    slide_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sender_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    conversation_visibility: Mapped[str | None] = mapped_column(String(16), nullable=True)
    source_kind: Mapped[str | None] = mapped_column(String(16), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class EvidenceConceptLink(Base):
    """一条证据可关联多个知识点；match_type 区分精确/候选/未匹配/待审。"""

    __tablename__ = "evidence_concept_links"
    __table_args__ = (
        UniqueConstraint("evidence_id", "knowledge_point_id", name="uq_evidence_concept"),
        Index("ix_ecl_point", "knowledge_point_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    evidence_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge_evidence.id", ondelete="CASCADE"), nullable=False
    )
    knowledge_point_id: Mapped[str | None] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="SET NULL"), nullable=True
    )
    match_type: Mapped[str] = mapped_column(String(16), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class StudentConceptState(Base):
    """学生×课程×知识点状态。状态由规则计算，模型不直接写 mastery_level。"""

    __tablename__ = "student_concept_states"
    __table_args__ = (
        UniqueConstraint(
            "student_id", "course_id", "knowledge_point_id", name="uq_student_concept_state"
        ),
        Index("ix_scs_course_point", "course_id", "knowledge_point_id"),
        Index("ix_scs_student", "student_id", "course_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    student_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    course_id: Mapped[str] = mapped_column(
        ForeignKey("courses.id", ondelete="RESTRICT"), nullable=False
    )
    knowledge_point_id: Mapped[str | None] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="SET NULL"), nullable=True
    )
    mastery_level: Mapped[str] = mapped_column(String(16), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    evidence_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    positive_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    negative_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    independent_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_evidence_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_analyzed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    analysis_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    state_reason: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class AnalyticsSnapshot(Base):
    """学情结论快照：结论 + 证据引用 + 覆盖率 + 生成时间 + 版本，支撑可追溯与成长。"""

    __tablename__ = "analytics_snapshots"
    __table_args__ = (
        Index("ix_snap_scope_course_time", "scope", "course_id", "generated_at"),
        Index("ix_snap_student", "student_id", "generated_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    scope: Mapped[str] = mapped_column(String(16), nullable=False)  # student / course
    student_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    course_id: Mapped[str] = mapped_column(
        ForeignKey("courses.id", ondelete="RESTRICT"), nullable=False
    )
    conclusion_text: Mapped[str | None] = mapped_column(String, nullable=True)
    evidence_ids: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    concept_ids: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    student_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    evidence_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    coverage_rate: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    main_error_types: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    source_classrooms: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    source_activities: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    analysis_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    model_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    data_insufficient: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class LearningRecommendation(Base):
    """Mia/系统生成的建议；关联快照与证据，保证建议可追溯。"""

    __tablename__ = "learning_recommendations"
    __table_args__ = (
        Index("ix_rec_scope_course", "scope", "course_id"),
        Index("ix_rec_student", "student_id", "generated_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    scope: Mapped[str] = mapped_column(String(16), nullable=False)
    student_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    course_id: Mapped[str] = mapped_column(
        ForeignKey("courses.id", ondelete="RESTRICT"), nullable=False
    )
    snapshot_id: Mapped[str | None] = mapped_column(
        ForeignKey("analytics_snapshots.id", ondelete="SET NULL"), nullable=True
    )
    content: Mapped[str] = mapped_column(String, nullable=False)
    evidence_ids: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    analysis_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
