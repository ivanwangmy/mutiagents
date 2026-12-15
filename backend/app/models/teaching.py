"""教学基础设施模型：课程画像、知识掌握证据、教学偏好与教学经验。

这些模型只承载「可追溯的事实或人工维护的配置」：

- ``CourseProfile`` 由管理员/授课教师维护，自动生成只允许确定性推导字段；
- ``KnowledgeEvidence`` 由学情事实确定性派生，保留来源表与来源行，禁止模型推断；
- ``LearnerPreference`` 记录学生显式选择，未选择时为 auto；
- ``TeachingExperience`` 为后续轮次的经验库预留，本轮只读不写。
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


def _uuid() -> str:
    return str(uuid.uuid4())


class CourseProfile(Base, TimestampMixin):
    """课程画像：一门培养方案课程一份，不重复创建课程实体。"""

    __tablename__ = "course_profiles"
    __table_args__ = (
        UniqueConstraint(
            "curriculum_course_id", name="uq_course_profile_curriculum_course"
        ),
        Index("ix_course_profile_version", "curriculum_version_id"),
        Index("ix_course_profile_scope", "school_id", "major_id", "status"),
        Index("ix_course_profile_course", "course_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    school_id: Mapped[str] = mapped_column(
        ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False
    )
    major_id: Mapped[str] = mapped_column(
        ForeignKey("majors.id", ondelete="RESTRICT"), nullable=False
    )
    curriculum_version_id: Mapped[str] = mapped_column(
        ForeignKey("curriculum_versions.id", ondelete="RESTRICT"), nullable=False
    )
    curriculum_course_id: Mapped[str] = mapped_column(
        ForeignKey("curriculum_courses.id", ondelete="CASCADE"), nullable=False
    )
    # 可选：绑定实际开课；同一门培养方案课程可能对应多个学期/班级。
    course_id: Mapped[str | None] = mapped_column(
        ForeignKey("courses.id", ondelete="SET NULL"), nullable=True
    )
    # theory / practice / theory_practice / unlabeled
    course_type: Mapped[str | None] = mapped_column(String(24), nullable=True)
    positioning: Mapped[str | None] = mapped_column(Text, nullable=True)
    objectives: Mapped[list] = mapped_column(JSON, default=list)
    core_domains: Mapped[list] = mapped_column(JSON, default=list)
    key_points: Mapped[list] = mapped_column(JSON, default=list)
    difficult_points: Mapped[list] = mapped_column(JSON, default=list)
    teaching_methods: Mapped[list] = mapped_column(JSON, default=list)
    # none / low / medium / high
    practice_level: Mapped[str | None] = mapped_column(String(16), nullable=True)
    assessment_methods: Mapped[list] = mapped_column(JSON, default=list)
    # 后续课程由培养方案先修关系反向推导，不重复维护。
    follow_up_course_ids: Mapped[list] = mapped_column(JSON, default=list)
    source_evidence: Mapped[dict] = mapped_column(JSON, default=dict)
    # 0-1，由 9 个必填维度的实际填写情况计算，不由模型补全。
    completeness: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    # draft / approved
    status: Mapped[str] = mapped_column(String(16), default="draft", nullable=False)
    updated_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class KnowledgeEvidence(Base):
    """学生知识掌握证据：由学习事件/测评结果确定性派生，带来源与置信度。"""

    __tablename__ = "knowledge_evidence"
    __table_args__ = (
        UniqueConstraint(
            "source_table",
            "source_id",
            "knowledge_point_id",
            name="uq_knowledge_evidence_source",
        ),
        Index("ix_knowledge_evidence_student", "student_id", "course_id", "occurred_at"),
        Index("ix_knowledge_evidence_point", "knowledge_point_id", "occurred_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    school_id: Mapped[str] = mapped_column(
        ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False
    )
    student_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    course_id: Mapped[str] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), nullable=False
    )
    knowledge_point_id: Mapped[str | None] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="SET NULL"), nullable=True
    )
    # question / quiz / homework / self_report / feedback
    evidence_type: Mapped[str] = mapped_column(String(16), nullable=False)
    correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    score_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    # 0-1，规则计算，见 learning_evidence_service.CONFIDENCE_RULES
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    source_table: Mapped[str] = mapped_column(String(32), nullable=False)
    source_id: Mapped[str] = mapped_column(String(64), nullable=False)
    # 第二轮扩展：三类证据分层与来源归因（均 nullable，历史行保持兼容）。
    evidence_layer: Mapped[str | None] = mapped_column(String(16), nullable=True)  # behavior/process/outcome
    learning_signal: Mapped[str | None] = mapped_column(String(32), nullable=True)
    evidence_quality: Mapped[str | None] = mapped_column(String(16), nullable=True)
    source_type: Mapped[str | None] = mapped_column(String(24), nullable=True)
    analysis_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    assistance_context: Mapped[str | None] = mapped_column(String(16), nullable=True)  # independent/after_hint/paraphrased/agent_generated
    source_message_id: Mapped[str | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL"), nullable=True
    )
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    # 截断预览、测评标题、错误点等；不保存对话全文或他人数据。
    detail: Mapped[dict] = mapped_column(JSON, default=dict)


class LearnerPreference(Base, TimestampMixin):
    """学生显式教学偏好；course_id 为空表示全局默认。"""

    __tablename__ = "learner_preferences"
    __table_args__ = (
        UniqueConstraint("user_id", "course_id", name="uq_learner_preference"),
        Index("ix_learner_preference_user", "user_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    school_id: Mapped[str] = mapped_column(
        ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    course_id: Mapped[str | None] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), nullable=True
    )
    # auto / concept_first / with_examples / with_graphs / with_cases /
    # with_code / step_by_step / hint_first / full_answer
    style: Mapped[str] = mapped_column(String(24), default="auto", nullable=False)
    preferences: Mapped[dict] = mapped_column(JSON, default=dict)


class TeachingExperience(Base, TimestampMixin):
    """已验证教学经验库（第五轮写入；本轮上下文只读取 validated）。"""

    __tablename__ = "teaching_experiences"
    __table_args__ = (
        Index("ix_teaching_experience_course", "course_id", "status"),
        Index("ix_teaching_experience_point", "knowledge_point_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    school_id: Mapped[str] = mapped_column(
        ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False
    )
    course_id: Mapped[str | None] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), nullable=True
    )
    knowledge_point_id: Mapped[str | None] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="SET NULL"), nullable=True
    )
    agent_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    trigger_conditions: Mapped[list] = mapped_column(JSON, default=list)
    # 问题特征与可能原因：描述「什么表现会触发这条经验」和「为什么会出现」。
    problem_pattern: Mapped[str | None] = mapped_column(Text, nullable=True)
    possible_cause: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 推荐策略与推荐执行者：只作为建议，不改变 Agent 核心配置或权限。
    recommended_strategies: Mapped[list] = mapped_column(JSON, default=list)
    recommended_agents: Mapped[list] = mapped_column(JSON, default=list)
    verification_method: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_case_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    validation_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # global / course / knowledge_point
    scope: Mapped[str] = mapped_column(
        String(24), default="knowledge_point", nullable=False
    )
    version: Mapped[str] = mapped_column(String(40), default="v1", nullable=False)
    supersedes_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    deprecated_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.5, nullable=False)
    # candidate / validated / active / deprecated
    status: Mapped[str] = mapped_column(String(16), default="candidate", nullable=False)
    source_task_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class TeachingExperienceValidation(Base):
    """经验验证记录：同一个测试用例只能为同一条经验计数一次。"""

    __tablename__ = "teaching_experience_validations"
    __table_args__ = (
        UniqueConstraint(
            "experience_id", "case_id", name="uq_teaching_experience_case"
        ),
        Index(
            "ix_teaching_experience_validation_exp",
            "experience_id",
            "created_at",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    school_id: Mapped[str] = mapped_column(
        ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False
    )
    experience_id: Mapped[str] = mapped_column(
        ForeignKey("teaching_experiences.id", ondelete="CASCADE"), nullable=False
    )
    case_id: Mapped[str] = mapped_column(String(64), nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
