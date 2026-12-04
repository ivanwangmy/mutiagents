"""测试评估记录与能力版本快照。

只保存真实评测运行产生的记录：

- ``EvaluationRecord``：用例、结果、规则问题、失败归因、优化建议与版本快照；
- ``CapabilityVersionSnapshot``：Prompt / 模型 / Planner / 工具 / 经验库 / 测试集
  的版本与内容哈希，用于追溯与人工回滚。

系统只提出建议，不自动修改 Prompt、人格或 Agent 配置。
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _uuid() -> str:
    return str(uuid.uuid4())


class CapabilityVersionSnapshot(Base):
    __tablename__ = "capability_version_snapshots"
    __table_args__ = (
        Index("ix_capability_snapshot_school", "school_id", "created_at"),
        Index("ix_capability_snapshot_hash", "snapshot_hash"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    school_id: Mapped[str] = mapped_column(
        ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False
    )
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    # 完整组件快照：prompts / models / planner / tools / experience / test_set
    payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), default="recorded", nullable=False
    )
    supersedes_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class EvaluationRecord(Base):
    __tablename__ = "evaluation_records"
    __table_args__ = (
        Index("ix_evaluation_record_school", "school_id", "created_at"),
        Index("ix_evaluation_record_case", "case_id", "created_at"),
        Index("ix_evaluation_record_status", "school_id", "status"),
        Index("ix_evaluation_record_category", "school_id", "category", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    school_id: Mapped[str] = mapped_column(
        ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False
    )
    course_id: Mapped[str | None] = mapped_column(
        ForeignKey("courses.id", ondelete="SET NULL"), nullable=True
    )
    task_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    conversation_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    case_id: Mapped[str] = mapped_column(String(64), nullable=False)
    case_title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # 用例类别与执行模式：regression 汇总按类别比较，mock / real 分开统计。
    category: Mapped[str | None] = mapped_column(String(32), nullable=True)
    mode: Mapped[str | None] = mapped_column(String(16), nullable=True)
    # manual / e2e / regression / runtime
    source: Mapped[str] = mapped_column(String(24), default="manual", nullable=False)
    # passed / failed / error / completed
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    issue_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failure_labels: Mapped[list] = mapped_column(JSON, default=list)
    attribution: Mapped[dict] = mapped_column(JSON, default=dict)
    suggestions: Mapped[list] = mapped_column(JSON, default=list)
    quality_report: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    case_payload: Mapped[dict] = mapped_column(JSON, default=dict)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    context: Mapped[dict] = mapped_column(JSON, default=dict)
    # 逐用例评测明细：真实回答、计划、工具轨迹与两类评分。
    actual_plan: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    actual_output: Mapped[str | None] = mapped_column(Text, nullable=True)
    tool_trace: Mapped[list | None] = mapped_column(JSON, default=list, nullable=True)
    rule_scores: Mapped[dict | None] = mapped_column(JSON, default=dict, nullable=True)
    judge_scores: Mapped[dict | None] = mapped_column(JSON, default=dict, nullable=True)
    # pending / spot_checked / rejected：高风险结论必须人工复核。
    review_status: Mapped[str] = mapped_column(
        String(16), default="pending", nullable=False
    )
    version_set: Mapped[dict | None] = mapped_column(JSON, default=dict, nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    version_snapshot_id: Mapped[str | None] = mapped_column(
        ForeignKey("capability_version_snapshots.id", ondelete="SET NULL"),
        nullable=True,
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
