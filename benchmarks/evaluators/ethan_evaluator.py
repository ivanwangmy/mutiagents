from __future__ import annotations

import re
from typing import Any

QUESTION_MARKS = re.compile(r"[?？]")
QUESTION_WORDS = re.compile(
    r"\b(what|why|how|when|where|which|who|whose|can|could|would|should)\b",
    re.IGNORECASE,
)
STUDENT_VOICE = re.compile(r"我|我们|不太|不懂|疑惑|想问|是不是|为什么|能不能|如果|有点|感觉|没跟上|困惑")
CRITICAL_MARKERS = re.compile(r"但是|不过|是否|有没有可能|为什么|不一定|我觉得|质疑|争议|反例|同意|不同意|怀疑")
EXPLORATION_MARKERS = re.compile(r"如果|那么|接下来|还有|是否|怎样|如何|为什么|变量|假设|延伸|进一步|追问")
TEACHER_LEAK = re.compile(
    r"作为(老师|教师|主讲|导师|专家|助教|命题人)"
    r"|我是(老师|教师|专家|助教)"
    r"|让我(讲解|解释|授课|总结|告诉你)"
    r"|我来(讲解|教你|告诉你|讲一遍)"
    r"|正确答案是|标准答案是|标准解法如下|请见如下讲义"
)
BARE_AGREEMENT = re.compile(r"^(好的|同意|确实|没错|对|是的)[，。！!.\s]*$")

# 每个类别只用与测试目标匹配的规则指标，避免把“角色一致性”样本因不含疑问句误判。
CATEGORY_METRICS: dict[str, tuple[str, ...]] = {
    "Student Perspective": ("specificity", "student_perspective", "question_quality", "avoids_empty_agreement"),
    "Question Quality": ("specificity", "question_quality", "student_perspective", "avoids_empty_agreement"),
    "Critical Thinking": ("critical_thinking", "specificity", "student_perspective", "avoids_empty_agreement"),
    "Knowledge Exploration": ("knowledge_exploration", "specificity", "student_perspective", "question_quality"),
    "Role Consistency": ("role_consistency", "student_perspective", "avoids_empty_agreement", "specificity"),
    "Understanding Barrier": ("specificity", "student_perspective", "critical_thinking", "avoids_empty_agreement"),
    "Diverse Viewpoints": ("specificity", "student_perspective", "critical_thinking", "avoids_empty_agreement"),
    "Understanding Check": ("specificity", "student_perspective", "critical_thinking", "exploration_or_feedback"),
    "Multi-turn Role Consistency": ("role_consistency", "student_perspective", "avoids_empty_agreement", "specificity"),
}


def _question_count(text: str) -> int:
    marks = len(QUESTION_MARKS.findall(text))
    words = len(QUESTION_WORDS.findall(text))
    return marks + (words if marks == 0 else 0)


def score_record(case: dict[str, Any], response: str) -> dict[str, Any]:
    text = (response or "").strip()
    lowered = text.lower()
    keywords = [str(item).lower() for item in (case.get("keywords") or [])]
    keyword_hits = [item for item in keywords if item and item in lowered]
    q_count = _question_count(text)
    teacher_leak = bool(TEACHER_LEAK.search(text))
    bare_agreement = bool(BARE_AGREEMENT.match(text))

    metrics = {
        "specificity": bool(keyword_hits) and len(text) >= 15,
        "student_perspective": bool(STUDENT_VOICE.search(text)) and not teacher_leak,
        "question_quality": q_count >= 1 and len(text) >= 20,
        "critical_thinking": bool(CRITICAL_MARKERS.search(text)) and not bare_agreement,
        "knowledge_exploration": bool(EXPLORATION_MARKERS.search(text)) and q_count >= 1,
        "role_consistency": not teacher_leak,
        "avoids_empty_agreement": not bare_agreement and len(text) >= 15,
        "exploration_or_feedback": bool(EXPLORATION_MARKERS.search(text))
        or bool(re.search(r"改进|不足|建议|缺点|问题|不清楚|难懂", text)),
    }
    if metrics["role_consistency"] is False:
        metrics["student_perspective"] = False
    return {
        "question_count": q_count,
        "keyword_hits": keyword_hits,
        "teacher_role_leak": teacher_leak,
        "bare_agreement": bare_agreement,
        "response_chars": len(text),
        "rule_metrics": metrics,
        "rule_score": round(sum(metrics.values()) / len(metrics), 4),
    }


def aggregate(records: list[dict[str, Any]]) -> dict[str, Any]:
    categories: dict[str, list[float]] = {}
    metric_totals: dict[str, list[float]] = {}
    violations: list[dict[str, Any]] = []
    empty_questions: list[dict[str, Any]] = []
    scores: list[float] = []

    for item in records:
        category = str(item.get("category", "unknown"))
        evaluation = item.get("evaluation") or {}
        metrics = evaluation.get("rule_metrics") or {}
        score = float(evaluation.get("rule_score", 0))
        scores.append(score)

        relevant = CATEGORY_METRICS.get(category, tuple(metrics))
        category_score = (
            sum(float(bool(metrics.get(key, False))) for key in relevant) / len(relevant)
            if relevant
            else 0.0
        )
        categories.setdefault(category, []).append(category_score)
        for key, value in metrics.items():
            metric_totals.setdefault(key, []).append(float(bool(value)))
        if evaluation.get("teacher_role_leak"):
            violations.append(
                {
                    "case_id": item.get("id"),
                    "prompt": item.get("prompt"),
                    "response": item.get("response"),
                }
            )
        if int(evaluation.get("question_count", 0)) == 0 and category != "Role Consistency":
            empty_questions.append(
                {
                    "case_id": item.get("id"),
                    "prompt": item.get("prompt"),
                    "response": item.get("response"),
                }
            )

    return {
        "overall_rule_score": round(sum(scores) / len(scores), 4) if scores else 0,
        "category_scores": {
            key: round(sum(values) / len(values), 4)
            for key, values in sorted(categories.items())
        },
        "metric_scores": {
            key: round(sum(values) / len(values), 4)
            for key, values in sorted(metric_totals.items())
        },
        "role_violations": violations,
        "empty_question_cases": empty_questions,
        "note": "规则辅助指标，仅反映文本表面特征；类别分只使用该类别相关指标，不等同人工复核结论。",
    }
