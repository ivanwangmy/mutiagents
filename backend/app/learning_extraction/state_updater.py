"""学生知识状态更新服务（第三轮）。

从 learning_evidence（按 student+course+point）汇总证据 → state_rules 计算 →
learning_data_service.upsert_concept_state 落库。模型不直接写 mastery_level。
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.learning_extraction.state_rules import ANALYSIS_VERSION, compute_state, summarize
from app.models import KnowledgeEvidence
from app.services import learning_data_service as data_svc

logger = get_logger(__name__)


async def refresh_states_for_student_course(
    db: AsyncSession, *, student_id: str, course_id: str
) -> dict[str, Any]:
    """重算该学生该课程下所有有证据知识点的状态。返回更新数量。"""
    rows = (
        await db.execute(
            select(KnowledgeEvidence).where(
                KnowledgeEvidence.student_id == student_id,
                KnowledgeEvidence.course_id == course_id,
            ).order_by(KnowledgeEvidence.occurred_at.asc())
        )
    ).scalars().all()

    by_point: dict[str, list[KnowledgeEvidence]] = {}
    for e in rows:
        key = e.knowledge_point_id or "__unmatched__"
        by_point.setdefault(key, []).append(e)

    updated = 0
    for point_id, evidence in by_point.items():
        stats = summarize(evidence)
        level, confidence, reason = compute_state(stats)
        await data_svc.upsert_concept_state(
            db,
            student_id=student_id,
            course_id=course_id,
            knowledge_point_id=None if point_id == "__unmatched__" else point_id,
            mastery_level=level,
            confidence=confidence,
            evidence_count=stats.total,
            positive_count=stats.positive,
            negative_count=stats.negative,
            independent_count=stats.independent,
            state_reason=reason,
            analysis_version=ANALYSIS_VERSION,
        )
        updated += 1
    logger.info("状态更新 student=%s course=%s points=%s", student_id, course_id, updated)
    return {"updated": updated, "analysis_version": ANALYSIS_VERSION}
