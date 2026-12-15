"""证据提取结构化输出与校验（第三轮）。

严格校验模型输出；任何 ID 字段都不接受模型编造——candidate_id 必须在候选集合内，
否则降级为 unmatched。校验失败返回可重试错误，不写库。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# 允许的枚举值（与 prompt.py 保持一致）
LAYERS = {"behavior", "process", "outcome"}
ASSISTANCE = {"independent", "after_hint", "paraphrased", "agent_generated"}
SIGNALS = {
    "correct_application",
    "conceptual_misunderstanding",
    "reasoning_error",
    "calculation_error",
    "partial_understanding",
    "knowledge_question",
    "self_report",
    "none",
}
QUALITY = {"high", "medium", "low"}
MATCH_TYPES = {"exact", "candidate", "unmatched", "pending_review"}

EXTRACTION_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": [
        "has_learning_evidence",
        "evidence_layer",
        "assistance_context",
        "learning_signal",
        "evidence_quality",
        "evidence_content",
        "confidence",
        "concepts",
    ],
    "properties": {
        "has_learning_evidence": {"type": "boolean"},
        "evidence_layer": {"type": "string", "enum": sorted(LAYERS)},
        "assistance_context": {"type": "string", "enum": sorted(ASSISTANCE)},
        "learning_signal": {"type": "string", "enum": sorted(SIGNALS)},
        "evidence_quality": {"type": "string", "enum": sorted(QUALITY)},
        "evidence_content": {"type": "string"},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "requires_followup": {"type": "boolean"},
        "main_error_type": {"type": ["string", "null"]},
        "concepts": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["concept_name", "match_type"],
                "properties": {
                    "concept_name": {"type": "string"},
                    "candidate_id": {"type": ["string", "null"]},
                    "match_type": {"type": "string", "enum": sorted(MATCH_TYPES)},
                },
            },
        },
    },
}


class ExtractionValidationError(ValueError):
    """结构化输出不满足契约。"""


@dataclass(slots=True)
class ConceptMention:
    concept_name: str
    candidate_id: str | None
    match_type: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "concept_name": self.concept_name,
            "candidate_id": self.candidate_id,
            "match_type": self.match_type,
        }


@dataclass(slots=True)
class ExtractionResult:
    has_learning_evidence: bool
    evidence_layer: str
    assistance_context: str
    learning_signal: str
    evidence_quality: str
    evidence_content: str
    confidence: float
    concepts: list[ConceptMention] = field(default_factory=list)
    requires_followup: bool = False
    main_error_type: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "has_learning_evidence": self.has_learning_evidence,
            "evidence_layer": self.evidence_layer,
            "assistance_context": self.assistance_context,
            "learning_signal": self.learning_signal,
            "evidence_quality": self.evidence_quality,
            "evidence_content": self.evidence_content,
            "confidence": self.confidence,
            "requires_followup": self.requires_followup,
            "main_error_type": self.main_error_type,
            "concepts": [c.to_dict() for c in self.concepts],
        }


def validate_extraction(
    raw: dict[str, Any], *, allowed_candidate_ids: set[str] | None = None
) -> ExtractionResult:
    """校验并清洗模型输出。candidate_id 不在候选集合内 → 降级 unmatched，防编造 ID。"""
    import jsonschema

    try:
        jsonschema.validate(instance=raw, schema=EXTRACTION_JSON_SCHEMA)
    except jsonschema.ValidationError as exc:
        raise ExtractionValidationError(str(exc)) from exc

    allowed = allowed_candidate_ids or set()
    concepts: list[ConceptMention] = []
    for item in raw.get("concepts", []):
        cid = item.get("candidate_id")
        mtype = item.get("match_type", "unmatched")
        name = str(item.get("concept_name", "")).strip()
        if cid and cid not in allowed:
            # 模型编造/越权的 ID 一律不接受。
            cid = None
            mtype = "unmatched"
        concepts.append(ConceptMention(concept_name=name, candidate_id=cid, match_type=mtype))

    return ExtractionResult(
        has_learning_evidence=bool(raw["has_learning_evidence"]),
        evidence_layer=raw["evidence_layer"],
        assistance_context=raw["assistance_context"],
        learning_signal=raw["learning_signal"],
        evidence_quality=raw["evidence_quality"],
        evidence_content=str(raw["evidence_content"]),
        confidence=float(raw["confidence"]),
        concepts=concepts,
        requires_followup=bool(raw.get("requires_followup", False)),
        main_error_type=raw.get("main_error_type"),
    )
