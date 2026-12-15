"""Mia 证据提取服务（第三轮）。

流程：原始交互 → 事件触发 → 证据提取任务 → Mia 分析 → 结构化校验 → learning_evidence。
- 证据提取与知识状态更新分离：本服务只写证据，状态由 state_rules + learning_data_service 计算。
- 异步执行、幂等、失败记录由 task_runner 提供。
- provider 可注入，测试无需打真实 API。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.learning_extraction.prompt import SYSTEM_PROMPT, build_user_prompt
from app.learning_extraction.schema import (
    ExtractionResult,
    ExtractionValidationError,
    validate_extraction,
)
from app.models import (
    EvidenceConceptLink,
    KnowledgeEvidence,
    KnowledgePoint,
    Message,
    MessageLearningContext,
)
from app.security.timeutil import utcnow

logger = get_logger(__name__)


class ExtractionProvider(Protocol):
    async def complete(self, messages: list[dict[str, Any]], **kwargs: Any) -> Any: ...


@dataclass(slots=True)
class ExtractionInput:
    message_id: str
    student_id: str
    course_id: str
    sender_kind: str = "user"
    content: str = ""
    history_hint: str | None = None
    analysis_version: str = "extract-v1"


@dataclass(slots=True)
class ExtractionOutcome:
    status: str  # success / skipped / failed
    evidence_id: str | None = None
    reason: str = ""
    result: ExtractionResult | None = None


class ExtractionError(RuntimeError):
    pass


async def _candidates(db: AsyncSession, course_id: str) -> list[dict[str, str]]:
    rows = (
        await db.execute(
            select(KnowledgePoint.id, KnowledgePoint.name).where(
                KnowledgePoint.course_id == course_id
            )
        )
    ).all()
    return [{"id": rid, "name": name} for rid, name in rows]


def _source_view(input: ExtractionInput, ctx: MessageLearningContext | None) -> dict[str, Any]:
    """构造给模型的来源视角，明确区分学生与 Agent，避免把 Agent 内容当学生证据。"""
    return {
        "message_id": input.message_id,
        "student_id": input.student_id,
        "course_id": input.course_id,
        "sender_kind": input.sender_kind,
        "content": input.content,
        "slide_index": ctx.slide_index if ctx else None,
        "visibility": ctx.conversation_visibility if ctx else None,
    }


async def extract_and_store(
    db: AsyncSession, *, input: ExtractionInput, provider: ExtractionProvider
) -> ExtractionOutcome:
    """对一条真实消息做证据提取并落库；以 (source_table, source_id, layer) 幂等。"""
    ctx = (
        await db.execute(
            select(MessageLearningContext).where(
                MessageLearningContext.message_id == input.message_id
            )
        )
    ).scalar_one_or_none()

    # 结构性排除：Agent / system 生成内容不作为学生证据。
    if input.sender_kind != "user":
        return ExtractionOutcome(status="skipped", reason="非学生发言（Agent/system），不作为掌握证据")

    from app.models import Course

    course = await db.get(Course, input.course_id)
    school_id = course.school_id if course and course.school_id else ""

    candidates = await _candidates(db, input.course_id)
    candidate_ids = {c["id"] for c in candidates}
    user_prompt = build_user_prompt(
        student_id=input.student_id,
        course_id=input.course_id,
        message_id=input.message_id,
        sender_kind=input.sender_kind,
        content=input.content,
        candidates=candidates,
        history_hint=input.history_hint,
    )
    try:
        response = await provider.complete(
            [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.1,
            response_format={"type": "json_object"},
        )
        raw = json.loads(response.content)
        result = validate_extraction(raw, allowed_candidate_ids=candidate_ids)
    except (ExtractionValidationError, json.JSONDecodeError, KeyError, TypeError) as exc:
        logger.warning("证据提取输出校验失败 message=%s: %s", input.message_id, exc)
        return ExtractionOutcome(status="failed", reason=f"结构化输出校验失败：{exc}")

    if not result.has_learning_evidence:
        return ExtractionOutcome(status="skipped", reason="无学习证据（寒暄/闲聊/Agent 内容）", result=result)

    # 幂等：同一 message + evidence_type 不重复落证据。
    source_id = input.message_id
    evidence_type = _signal_to_type(result.learning_signal)
    existing = (
        await db.execute(
            select(KnowledgeEvidence).where(
                KnowledgeEvidence.source_table == "messages",
                KnowledgeEvidence.source_id == source_id,
                KnowledgeEvidence.evidence_type == evidence_type,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return ExtractionOutcome(status="success", evidence_id=existing.id, reason="幂等命中", result=result)

    # 一条消息可涉及多知识点；主证据取第一个匹配知识点，其余写 evidence_concept_links。
    primary_point = next((c.candidate_id for c in result.concepts if c.candidate_id), None)
    correct = True if result.learning_signal in {"correct_application"} else (
        False if result.learning_signal in {
            "conceptual_misunderstanding", "reasoning_error", "calculation_error"
        } else None
    )
    evidence = KnowledgeEvidence(
        student_id=input.student_id,
        course_id=input.course_id,
        school_id=school_id,
        knowledge_point_id=primary_point,
        evidence_type=evidence_type,
        correct=correct,
        confidence=result.confidence,
        source_table="messages",
        source_id=source_id,
        source_message_id=input.message_id,
        evidence_layer=result.evidence_layer,
        learning_signal=result.learning_signal,
        evidence_quality=result.evidence_quality,
        source_type=(ctx.conversation_visibility if ctx and ctx.conversation_visibility else "course"),
        assistance_context=result.assistance_context,
        analysis_version=input.analysis_version,
        occurred_at=utcnow(),
        detail={"content": result.evidence_content, "main_error_type": result.main_error_type},
    )
    db.add(evidence)
    await db.flush()

    for c in result.concepts:
        if c.candidate_id:
            db.add(
                EvidenceConceptLink(
                    evidence_id=evidence.id,
                    knowledge_point_id=c.candidate_id,
                    match_type=c.match_type,
                    confidence=result.confidence,
                )
            )
    await db.flush()
    return ExtractionOutcome(status="success", evidence_id=evidence.id, result=result)


def _signal_to_type(signal: str) -> str:
    mapping = {
        "correct_application": "knowledge_application",
        "conceptual_misunderstanding": "conceptual_misunderstanding",
        "reasoning_error": "reasoning_error",
        "calculation_error": "calculation_error",
        "partial_understanding": "partial_understanding",
        "knowledge_question": "knowledge_question",
        "self_report": "self_report",
        "none": "behavior",
    }
    return mapping.get(signal, "behavior")
