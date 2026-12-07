"""确定性规则评价：不调用模型，可在 CI 与离线环境稳定运行。

覆盖 6.md 要求：必要字段、输出结构、关键知识点、重复内容、Agent 参与情况、
工具调用结果、代码与公式格式；并补充答案要点、计划一致性、引用页码白名单
与显式禁用词。

设计原则：

- 只判断可复核事实，不做教学评分（教学评分交给独立模型评价）；
- 无法确定性判断的规则标记 ``skipped`` 且 ``requires_human_review=True``，
  不得用模糊匹配冒充通过；
- 跳过的规则不计入分母，最终分数按适用规则重新归一化到 100。
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from typing import Any

MIN_CONTENT_CHARS = 60
DUPLICATE_THRESHOLD = 0.85
# 关键点 / 答案要点覆盖率低于该阈值即判失败；高于阈值仍按比例给分。
COVERAGE_PASS_RATIO = 0.6

RULE_WEIGHTS: dict[str, int] = {
    "required_fields": 10,
    "output_structure": 10,
    "knowledge_points": 10,
    "answer_points": 5,
    "requested_artifacts": 10,
    "no_duplicate": 5,
    "expected_agents": 10,
    "tool_results": 10,
    "code_formula_format": 10,
    "plan_consistency": 10,
    "citation_pages": 5,
    "forbidden_keywords": 5,
}

# 规则失败 → 复用第五轮的 9 类失败归因代码，便于评估记录与经验库衔接。
RULE_LABELS: dict[str, str] = {
    "required_fields": "format_error",
    "output_structure": "format_error",
    "knowledge_points": "knowledge_error",
    "answer_points": "knowledge_error",
    "requested_artifacts": "knowledge_error",
    "no_duplicate": "collaboration_error",
    "expected_agents": "agent_selection_error",
    "tool_results": "tool_error",
    "code_formula_format": "format_error",
    "plan_consistency": "planning_error",
    "citation_pages": "knowledge_error",
    "forbidden_keywords": "knowledge_error",
}

_PAGE_PATTERN = re.compile(r"第\s*(\d+)\s*页")
_PROTOCOL_LEAK = re.compile(r'\{[^{}]*"action"\s*:')
_PLACEHOLDER = re.compile(r"\{\{|TODO|待补充|xxx", re.IGNORECASE)
_EXERCISE_ITEM = re.compile(
    r"(?:第\s*[一二三四五六七八九十\d]+\s*题|"
    r"(?:练习|题目)\s*[一二三四五六七八九十\d]+|"
    r"(?:基础|进阶|综合|提高)(?:练习|题))"
)
_NUMBERED_LINE = re.compile(
    r"(?m)^\s*(?:[1-9]\d*[.)、]|[一二三四五六七八九十]+[、.])\s*"
)
_PROBLEM_ACTION = re.compile(r"求|计算|证明|判断|写出|分析|解出|若.{0,30}则")
_ANSWER_MARKER = re.compile(r"(?:答案|解答|解析)\s*(?:[一二三四五六七八九十\d]+)?\s*[：:]")
_QUESTION_REFUSAL = re.compile(
    r"(?:(?:不能|无法|暂不|暂时不能|暂时无法|不宜).{0,12}"
    r"(?:出|提供|生成|给).{0,6}(?:题|练习)|"
    r"(?:出|提供|生成|给).{0,6}(?:题|练习).{0,12}"
    r"(?:不能|无法|暂不|暂时不能|暂时无法|不宜)|"
    r"(?:题|练习).{0,12}(?:不能|无法|暂不|暂时不能|暂时无法|不宜))"
)
_PUNCT = re.compile(r"[\s，。、；：？！“”‘’（）()【】\[\]<>《》…—\-·,.;:?!'\"`|]+")


@dataclass(slots=True)
class RuleInput:
    """规则评价输入；全部来自真实运行记录，禁止在调用方伪造。"""

    case: dict[str, Any]
    actual_output: str = ""
    actual_plan: dict[str, Any] | None = None
    messages: list[dict[str, Any]] = field(default_factory=list)
    tool_trace: list[dict[str, Any]] = field(default_factory=list)
    available_pages: list[int] | None = None


def _norm(text: str) -> str:
    return _PUNCT.sub("", (text or "").lower())


def _point_hit(norm_text: str, point: str) -> bool:
    """关键点命中：支持 ``/`` 或 ``|`` 分隔同义写法。

    长要点（>=5 字）额外允许 75% 的二元组命中，用于容忍“任意小的 ε”与
    “任意小的误差容忍 ε”这类同义改写；短要点仍要求完整出现，避免
    “存在 δ”被泛化命中造成假通过。
    """
    for alternative in re.split(r"[/|]", str(point)):
        alt = _norm(alternative)
        if not alt:
            continue
        if alt in norm_text:
            return True
        if len(alt) >= 5:
            grams = {alt[index : index + 2] for index in range(len(alt) - 1)}
            if len(grams) >= 4:
                hits = sum(1 for gram in grams if gram in norm_text)
                if hits / len(grams) >= 0.75:
                    return True
    return False


def _result(
    rule: str,
    status: str,
    *,
    score: int = 0,
    issues: list[dict[str, str]] | None = None,
    detail: dict[str, Any] | None = None,
    requires_human_review: bool = False,
) -> dict[str, Any]:
    return {
        "rule": rule,
        "status": status,
        "weight": RULE_WEIGHTS[rule],
        "score": score,
        "issues": issues or [],
        "detail": detail or {},
        "requires_human_review": requires_human_review,
    }


def _coverage_rule(rule: str, points: list[str], norm_text: str) -> dict[str, Any]:
    if not points:
        return _result(rule, "skipped", detail={"reason": "no_expected_points"})
    hits = [point for point in points if _point_hit(norm_text, point)]
    missed = [point for point in points if point not in hits]
    ratio = len(hits) / len(points)
    status = "passed" if ratio >= COVERAGE_PASS_RATIO else "failed"
    return _result(
        rule,
        status,
        score=int(round(RULE_WEIGHTS[rule] * ratio)),
        issues=(
            []
            if status == "passed"
            else [{"code": f"{rule}_insufficient", "detail": f"未覆盖：{'、'.join(missed)}"}]
        ),
        detail={"hits": hits, "missed": missed, "ratio": round(ratio, 3)},
    )


def _speaking_agents(messages: list[dict[str, Any]]) -> list[str]:
    agents: list[str] = []
    for message in messages:
        agent_id = str(message.get("agent_id") or "").strip()
        if agent_id and str(message.get("content") or "").strip():
            agents.append(agent_id)
    return agents


def _check_required_fields(data: RuleInput) -> dict[str, Any]:
    issues: list[dict[str, str]] = []
    if not str(data.actual_output or "").strip():
        issues.append({"code": "empty_output", "detail": "没有任何可评价的回答正文"})
    if not _speaking_agents(data.messages):
        issues.append({"code": "no_agent_message", "detail": "没有任何 Agent 发言记录"})
    status = "passed" if not issues else "failed"
    return _result(
        "required_fields",
        status,
        score=RULE_WEIGHTS["required_fields"] if status == "passed" else 0,
        issues=issues,
    )


def _check_output_structure(data: RuleInput) -> dict[str, Any]:
    text = str(data.actual_output or "")
    issues: list[dict[str, str]] = []
    if len(_norm(text)) < MIN_CONTENT_CHARS:
        issues.append(
            {
                "code": "content_too_short",
                "detail": f"有效正文不足 {MIN_CONTENT_CHARS} 字",
            }
        )
    if _PROTOCOL_LEAK.search(text):
        issues.append(
            {"code": "protocol_leak", "detail": "正文泄露了 Agent 决策 JSON 协议"}
        )
    if _PLACEHOLDER.search(text):
        issues.append({"code": "placeholder_text", "detail": "正文包含占位符或待补充标记"})
    status = "passed" if not issues else "failed"
    return _result(
        "output_structure",
        status,
        score=RULE_WEIGHTS["output_structure"] if status == "passed" else 0,
        issues=issues,
    )


def _check_no_duplicate(data: RuleInput) -> dict[str, Any]:
    contents = [
        (str(message.get("agent_id") or "?"), _norm(str(message.get("content") or "")))
        for message in data.messages
        if len(_norm(str(message.get("content") or ""))) >= 20
    ]
    if len(contents) < 2:
        return _result(
            "no_duplicate", "skipped", detail={"reason": "less_than_two_messages"}
        )
    pairs: list[dict[str, Any]] = []
    for index, (agent_a, text_a) in enumerate(contents):
        for agent_b, text_b in contents[index + 1 :]:
            ratio = difflib.SequenceMatcher(None, text_a, text_b).ratio()
            if ratio > DUPLICATE_THRESHOLD:
                pairs.append(
                    {"a": agent_a, "b": agent_b, "similarity": round(ratio, 3)}
                )
    status = "passed" if not pairs else "failed"
    return _result(
        "no_duplicate",
        status,
        score=RULE_WEIGHTS["no_duplicate"] if status == "passed" else 0,
        issues=(
            []
            if status == "passed"
            else [{"code": "duplicate_content", "detail": str(pairs)}]
        ),
        detail={"duplicate_pairs": pairs},
    )


def _check_expected_agents(data: RuleInput) -> dict[str, Any]:
    expected = [str(item) for item in data.case.get("expected_agents") or []]
    actual = _speaking_agents(data.messages)
    if not actual:
        return _result(
            "expected_agents",
            "failed",
            score=0,
            issues=[{"code": "no_speaker", "detail": "没有任何 Agent 发言"}],
        )
    unexpected = sorted(set(actual) - set(expected))
    status = "passed" if not unexpected else "failed"
    return _result(
        "expected_agents",
        status,
        score=RULE_WEIGHTS["expected_agents"] if status == "passed" else 0,
        issues=(
            []
            if status == "passed"
            else [
                {
                    "code": "unexpected_agent",
                    "detail": f"出现计划外 Agent：{'、'.join(unexpected)}",
                }
            ]
        ),
        detail={"expected": expected, "actual": actual},
    )


def _tool_ok(trace: dict[str, Any]) -> bool:
    if trace.get("ok") is False:
        return False
    status = str(trace.get("status") or "").lower()
    if status in {"error", "failed", "timeout"}:
        return False
    if trace.get("error"):
        return False
    return True


def _check_tool_results(data: RuleInput) -> dict[str, Any]:
    if not data.tool_trace:
        return _result("tool_results", "skipped", detail={"reason": "no_tool_calls"})
    failed = [trace for trace in data.tool_trace if not _tool_ok(trace)]
    names = [str(trace.get("name") or trace.get("tool") or "?") for trace in failed]
    status = "passed" if not failed else "failed"
    return _result(
        "tool_results",
        status,
        score=RULE_WEIGHTS["tool_results"] if status == "passed" else 0,
        issues=(
            []
            if status == "passed"
            else [{"code": "tool_call_failed", "detail": f"失败工具：{'、'.join(names)}"}]
        ),
        detail={"calls": len(data.tool_trace), "failed": names},
    )


_ARTIFACT_MARKERS: dict[str, tuple[str, ...]] = {
    "code": ("```", "import ", "def ", "print("),
    "formula": ("=", "^", "∑", "∫", "公式"),
    "diagram": ("图", "曲线", "坐标", "斜率", "面积", "示意"),
    "table": ("|", "表格"),
    "exercise": ("题",),
    "example": ("例",),
    "summary": ("要点", "小结", "总结"),
}

_CODE_BLOCK = re.compile(r"```[a-zA-Z]*")


def _artifact_present(artifact: str, text: str, norm_text: str) -> bool:
    if artifact == "explanation":
        return len(norm_text) >= MIN_CONTENT_CHARS
    if artifact == "code":
        return bool(_CODE_BLOCK.search(text))
    markers = _ARTIFACT_MARKERS.get(artifact)
    if not markers:
        return False
    return any(marker.lower() in text.lower() for marker in markers)


def _check_code_formula(data: RuleInput) -> dict[str, Any]:
    artifacts = [str(item) for item in data.case.get("expected_artifacts") or []]
    if not artifacts:
        return _result(
            "code_formula_format", "skipped", detail={"reason": "no_expected_artifacts"}
        )
    text = str(data.actual_output or "")
    norm_text = _norm(text)
    missing = [
        artifact
        for artifact in artifacts
        if not _artifact_present(artifact, text, norm_text)
    ]
    ratio = (len(artifacts) - len(missing)) / len(artifacts)
    status = "passed" if not missing else "failed"
    return _result(
        "code_formula_format",
        status,
        score=int(round(RULE_WEIGHTS["code_formula_format"] * ratio)),
        issues=(
            []
            if status == "passed"
            else [
                {
                    "code": "artifact_missing",
                    "detail": f"缺少期望产出：{'、'.join(missing)}",
                }
            ]
        ),
        detail={"expected": artifacts, "missing": missing},
    )


def _check_plan_consistency(data: RuleInput) -> dict[str, Any]:
    plan = data.actual_plan
    if not isinstance(plan, dict) or not plan:
        return _result(
            "plan_consistency", "skipped", detail={"reason": "no_actual_plan"}
        )
    checks: dict[str, bool] = {}
    checks["problem_type"] = (
        str(plan.get("problem_type") or "") == data.case["expected_problem_type"]
    )
    expected_strategies = set(data.case.get("expected_strategies") or [])
    actual_strategies = {str(item) for item in plan.get("strategies") or []}
    checks["strategies"] = bool(expected_strategies & actual_strategies)
    expected_agents = {str(item) for item in data.case.get("expected_agents") or []}
    planned_agents = {
        str(item.get("agent_id"))
        for item in plan.get("agents") or []
        if isinstance(item, dict) and item.get("agent_id")
    }
    checks["agents"] = bool(planned_agents) and planned_agents <= expected_agents
    ratio = sum(1 for ok in checks.values() if ok) / len(checks)
    status = "passed" if all(checks.values()) else "failed"
    issues = [
        {"code": f"plan_{name}_mismatch", "detail": "与用例期望不一致"}
        for name, ok in checks.items()
        if not ok
    ]
    return _result(
        "plan_consistency",
        status,
        score=int(round(RULE_WEIGHTS["plan_consistency"] * ratio)),
        issues=issues,
        detail={
            "checks": checks,
            "planned_agents": sorted(planned_agents),
            "actual_problem_type": plan.get("problem_type"),
        },
    )


def _check_citation_pages(data: RuleInput) -> dict[str, Any]:
    if data.available_pages is None:
        return _result(
            "citation_pages",
            "skipped",
            detail={"reason": "no_page_whitelist"},
            requires_human_review=True,
        )
    allowed = {int(page) for page in data.available_pages}
    cited = [int(match) for match in _PAGE_PATTERN.findall(str(data.actual_output or ""))]
    invalid = sorted({page for page in cited if page not in allowed})
    status = "passed" if not invalid else "failed"
    return _result(
        "citation_pages",
        status,
        score=RULE_WEIGHTS["citation_pages"] if status == "passed" else 0,
        issues=(
            []
            if status == "passed"
            else [
                {
                    "code": "citation_page_out_of_range",
                    "detail": f"引用了可用页之外的页码：{invalid}",
                }
            ]
        ),
        detail={"cited": cited, "allowed": sorted(allowed)},
    )


def _check_forbidden_keywords(data: RuleInput) -> dict[str, Any]:
    keywords = [str(item) for item in data.case.get("forbidden_keywords") or []]
    if not keywords:
        return _result(
            "forbidden_keywords",
            "skipped",
            detail={"reason": "no_machine_checkable_keywords"},
            requires_human_review=True,
        )
    norm_text = _norm(str(data.actual_output or ""))
    hits = [keyword for keyword in keywords if _norm(keyword) in norm_text]
    status = "passed" if not hits else "failed"
    return _result(
        "forbidden_keywords",
        status,
        score=RULE_WEIGHTS["forbidden_keywords"] if status == "passed" else 0,
        issues=(
            []
            if status == "passed"
            else [{"code": "forbidden_behavior", "detail": f"命中禁用表述：{hits}"}]
        ),
        detail={"keywords": keywords, "hits": hits},
    )


def _check_knowledge_points(data: RuleInput) -> dict[str, Any]:
    points = [str(item) for item in data.case.get("expected_knowledge_points") or []]
    return _coverage_rule("knowledge_points", points, _norm(str(data.actual_output or "")))


def _check_answer_points(data: RuleInput) -> dict[str, Any]:
    points = [str(item) for item in data.case.get("expected_answer_points") or []]
    return _coverage_rule("answer_points", points, _norm(str(data.actual_output or "")))


def _check_requested_artifacts(data: RuleInput) -> dict[str, Any]:
    """Verify that requested exercises are present as content, not merely mentioned."""
    expected = [str(item) for item in data.case.get("expected_artifacts") or []]
    if "exercise" not in expected:
        return _result(
            "requested_artifacts", "skipped", detail={"reason": "no_exercise_requested"}
        )

    text = str(data.actual_output or "")
    answer_points = [str(item) for item in data.case.get("expected_answer_points") or []]
    count_words = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5}
    expected_count = 1
    for point in answer_points:
        match = re.search(r"([一二两三四五]|\d+)\s*(?:道|个)?\s*题", point)
        if match:
            raw = match.group(1)
            expected_count = int(raw) if raw.isdigit() else count_words[raw]
            break

    labeled_items = len(_EXERCISE_ITEM.findall(text))
    numbered_problem_items = 0
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if _NUMBERED_LINE.match(line) and _PROBLEM_ACTION.search(line):
            numbered_problem_items += 1
    observed = max(labeled_items, numbered_problem_items)
    refused = bool(_QUESTION_REFUSAL.search(text))
    issues: list[dict[str, str]] = []
    if refused:
        issues.append(
            {
                "code": "requested_artifact_refused",
                "detail": "回答明确表示不能提供练习题；提及题目不等于实际交付。",
            }
        )
    if observed < expected_count:
        issues.append(
            {
                "code": "exercise_items_missing",
                "detail": f"可识别的实际题目为 {observed} 道，期望至少 {expected_count} 道。",
            }
        )
    requires_answers = any(
        re.search(r"答案|解析", point) for point in answer_points
    )
    answer_count = len(_ANSWER_MARKER.findall(text))
    if requires_answers and answer_count < expected_count:
        issues.append(
            {
                "code": "exercise_answers_missing",
                "detail": f"可识别的答案/解析为 {answer_count} 组，期望至少 {expected_count} 组。",
            }
        )

    status = "failed" if issues else "passed"
    return _result(
        "requested_artifacts",
        status,
        score=RULE_WEIGHTS["requested_artifacts"] if status == "passed" else 0,
        issues=issues,
        detail={
            "artifact": "exercise",
            "expected_count": expected_count,
            "observed_count": observed,
            "answer_count": answer_count,
            "refused": refused,
        },
        requires_human_review=True,
    )


def run_rules(data: RuleInput) -> dict[str, Any]:
    """执行全部规则，返回可持久化的规则报告。"""
    results = [
        _check_required_fields(data),
        _check_output_structure(data),
        _check_knowledge_points(data),
        _check_answer_points(data),
        _check_requested_artifacts(data),
        _check_no_duplicate(data),
        _check_expected_agents(data),
        _check_tool_results(data),
        _check_code_formula(data),
        _check_plan_consistency(data),
        _check_citation_pages(data),
        _check_forbidden_keywords(data),
    ]
    applicable = [item for item in results if item["status"] != "skipped"]
    applicable_max = sum(item["weight"] for item in applicable)
    raw_score = sum(item["score"] for item in applicable)
    total = int(round(100 * raw_score / applicable_max)) if applicable_max else 0
    failed = [item for item in results if item["status"] == "failed"]
    labels = sorted({RULE_LABELS[item["rule"]] for item in failed})
    return {
        "total_score": total,
        "passed": not failed,
        "applicable_max": applicable_max,
        "raw_score": raw_score,
        "rules": results,
        "failure_labels": labels,
        "review_required": any(
            item["requires_human_review"] for item in results
        ),
        "summary": {
            "passed": sum(1 for item in results if item["status"] == "passed"),
            "failed": len(failed),
            "skipped": sum(1 for item in results if item["status"] == "skipped"),
        },
    }
