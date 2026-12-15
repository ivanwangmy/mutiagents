"""规则化知识点状态计算（第三轮）。

任务书硬约束：
- 证据提取与状态更新分开；Mia 只提证据，后端按规则算状态。
- 禁止一次错误=薄弱、一次正确=掌握。
- 历史强独立掌握 + 最近一次错误 → needs_observation，不直接退步。
- 状态：not_assessed/emerging/developing/proficient/needs_support。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.models import KnowledgeEvidence

ANALYSIS_VERSION = "state-v1"


@dataclass(slots=True)
class EvidenceStats:
    total: int = 0
    positive: int = 0
    negative: int = 0
    independent: int = 0
    after_hint: int = 0
    paraphrased: int = 0
    recent_negative: bool = False
    has_outcome: bool = False


def summarize(evidence: list[KnowledgeEvidence]) -> EvidenceStats:
    stats = EvidenceStats()
    for e in evidence:
        stats.total += 1
        layer = e.evidence_layer or ""
        assist = e.assistance_context or ""
        if e.correct is True or (e.score_ratio is not None and e.score_ratio >= 0.8):
            stats.positive += 1
        if e.correct is False or (e.score_ratio is not None and e.score_ratio < 0.5):
            stats.negative += 1
        if assist == "independent":
            stats.independent += 1
        elif assist == "after_hint":
            stats.after_hint += 1
        elif assist == "paraphrased":
            stats.paraphrased += 1
        if layer == "outcome":
            stats.has_outcome = True
    # 最近一条是否为负向（按 occurred_at 排序由调用方保证）
    if evidence:
        last = evidence[-1]
        stats.recent_negative = last.correct is False or (
            last.score_ratio is not None and last.score_ratio < 0.5
        )
    return stats


def compute_state(stats: EvidenceStats) -> tuple[str, float, dict[str, Any]]:
    """返回 (mastery_level, confidence, state_reason)。"""
    reason: dict[str, Any] = {
        "rule": "state-v1",
        "evidence_count": stats.total,
        "positive": stats.positive,
        "negative": stats.negative,
        "independent": stats.independent,
        "after_hint": stats.after_hint,
        "paraphrased": stats.paraphrased,
        "has_outcome": stats.has_outcome,
    }

    if stats.total == 0:
        return "not_assessed", 0.0, {**reason, "why": "无有效证据，不因未参与判为不会"}

    # 历史强独立掌握：多次独立正向 + 客观结果，即使最近一次错也不直接退步。
    strong_mastery = stats.independent >= 2 and stats.positive >= 2 and stats.has_outcome
    if strong_mastery and stats.recent_negative:
        return "proficient", 0.75, {
            **reason,
            "mastery_level": "proficient",
            "needs_observation": True,
            "why": "历史有强独立掌握证据，最近一次错误仅标记观察，不判定退步",
        }

    # 反复错误（多次负向且缺少独立正向）→ needs_support
    if stats.negative >= 2 and stats.independent == 0:
        return "needs_support", 0.8, {**reason, "why": "多次负向证据且无独立正确，判定需要支持"}

    # 独立正确 + 结果证据 → proficient
    if stats.independent >= 2 and stats.has_outcome and stats.positive > stats.negative:
        return "proficient", 0.85, {**reason, "why": "多次独立正确且有结果证据"}

    # 有正确（含提示后）→ developing
    if stats.positive >= 1:
        level = "developing"
        return level, 0.6, {**reason, "why": "存在正确证据但独立性/结果证据不足"}

    # 仅负向一次 → emerging（单一错误不定薄弱）
    if stats.negative == 1:
        return "emerging", 0.5, {**reason, "why": "仅一次负向证据，标记初步形成，不直接判薄弱"}

    # 仅接触/中性 → emerging 低置信
    return "emerging", 0.3, {**reason, "why": "仅有接触/中性证据"}
