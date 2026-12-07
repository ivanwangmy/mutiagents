"""第六轮 S2：确定性规则评价。"""

from __future__ import annotations

import copy

from evaluation.loader import load_all_cases
from evaluation.rules import RULE_LABELS, RULE_WEIGHTS, RuleInput, run_rules

BASE_CASE = copy.deepcopy(
    next(case for case in load_all_cases() if case["case_id"] == "KT-001")
)

GOOD_TEXT = (
    "导数的几何意义是曲线在某一点处切线的斜率：把割线极限的位置作为切线，"
    "切线斜率就是该点的导数值。因此导数同时表示瞬时变化率：当自变量的改变量趋于零时，"
    "函数值的平均变化率趋于一个确定值，这个极限值就是导数。理解时要同时把握割线极限、"
    "切线斜率与瞬时变化率三层含义，并注意可导必连续、连续不一定可导。"
)

GOOD_PLAN = {
    "problem_type": "concept_explanation",
    "strategies": ["conceptual_explanation"],
    "agents": [{"agent_id": "alex"}, {"agent_id": "mia"}],
}


def _input(**overrides) -> RuleInput:
    payload = {
        "case": copy.deepcopy(BASE_CASE),
        "actual_output": GOOD_TEXT,
        "actual_plan": copy.deepcopy(GOOD_PLAN),
        "messages": [{"agent_id": "alex", "content": GOOD_TEXT}],
        "tool_trace": [],
        "available_pages": None,
    }
    payload.update(overrides)
    return RuleInput(**payload)


def _rule(report: dict, name: str) -> dict:
    return next(item for item in report["rules"] if item["rule"] == name)


def test_good_answer_scores_full_marks() -> None:
    report = run_rules(_input())
    assert report["passed"] is True
    assert report["total_score"] == 100
    assert report["failure_labels"] == []
    assert report["review_required"] is True  # 引用页码与禁用词转人工抽检


def test_rule_report_shape() -> None:
    report = run_rules(_input())
    assert set(report) == {
        "total_score",
        "passed",
        "applicable_max",
        "raw_score",
        "rules",
        "failure_labels",
        "review_required",
        "summary",
    }
    names = {item["rule"] for item in report["rules"]}
    assert names == set(RULE_WEIGHTS)
    assert sum(RULE_WEIGHTS.values()) == 100


def test_empty_output_fails_required_fields() -> None:
    report = run_rules(_input(actual_output="", messages=[]))
    rule = _rule(report, "required_fields")
    assert rule["status"] == "failed"
    assert {issue["code"] for issue in rule["issues"]} == {
        "empty_output",
        "no_agent_message",
    }
    assert "format_error" in report["failure_labels"]


def test_short_output_fails_structure() -> None:
    report = run_rules(_input(actual_output="导数就是斜率。"))
    rule = _rule(report, "output_structure")
    assert rule["status"] == "failed"
    assert any(issue["code"] == "content_too_short" for issue in rule["issues"])


def test_protocol_leak_is_detected() -> None:
    leaked = GOOD_TEXT + '{"action":"RESPOND","content":"..."}'
    report = run_rules(_input(actual_output=leaked))
    rule = _rule(report, "output_structure")
    assert any(issue["code"] == "protocol_leak" for issue in rule["issues"])


def test_unexpected_agent_fails_participation() -> None:
    report = run_rules(
        _input(messages=[{"agent_id": "ethan", "content": GOOD_TEXT}])
    )
    rule = _rule(report, "expected_agents")
    assert rule["status"] == "failed"
    assert "agent_selection_error" in report["failure_labels"]


def test_subset_of_expected_agents_passes() -> None:
    report = run_rules(_input(messages=[{"agent_id": "alex", "content": GOOD_TEXT}]))
    assert _rule(report, "expected_agents")["status"] == "passed"


def test_answer_points_partial_credit() -> None:
    partial = "导数的几何意义是切线斜率，其余内容略。" * 5
    report = run_rules(_input(actual_output=partial))
    rule = _rule(report, "answer_points")
    assert rule["status"] == "failed"
    assert rule["detail"]["ratio"] == round(1 / 3, 3)
    assert rule["score"] == int(round(RULE_WEIGHTS["answer_points"] / 3))
    assert "knowledge_error" in report["failure_labels"]


def test_requested_exercise_fails_when_only_refused_and_mentioned() -> None:
    case = copy.deepcopy(BASE_CASE)
    case["expected_artifacts"] = ["exercise", "explanation"]
    case["expected_answer_points"] = ["三道题", "答案"]
    text = (
        "这三道题我暂时不能出，因为没有找到已审核的课程资料。"
        "我可以等你补充课件后再出题。"
    )
    report = run_rules(_input(case=case, actual_output=text))
    rule = _rule(report, "requested_artifacts")
    assert rule["status"] == "failed"
    assert rule["detail"]["observed_count"] == 0
    assert rule["detail"]["refused"] is True
    assert {issue["code"] for issue in rule["issues"]} == {
        "requested_artifact_refused",
        "exercise_items_missing",
        "exercise_answers_missing",
    }


def test_requested_exercise_passes_when_items_and_answers_are_present() -> None:
    case = copy.deepcopy(BASE_CASE)
    case["expected_artifacts"] = ["exercise", "explanation"]
    case["expected_answer_points"] = ["三道题", "答案"]
    text = """练习一（基础）：若价格上涨，需求量不变，需求价格弹性是多少？
答案一：需求价格弹性为 0。
练习二（进阶）：需求量从 100 降到 80，价格从 10 涨到 12，计算弧弹性。
答案二：按中点法代入公式计算。
练习三（综合）：已知需求函数 Q=120-2P，求 P=20 时的点弹性。
答案三：由需求函数求导后代入点弹性公式。"""
    report = run_rules(_input(case=case, actual_output=text))
    rule = _rule(report, "requested_artifacts")
    assert rule["status"] == "passed"
    assert rule["detail"]["observed_count"] == 3
    assert rule["detail"]["answer_count"] == 3


def test_requested_artifact_rule_skips_when_no_exercise_requested() -> None:
    report = run_rules(_input())
    assert _rule(report, "requested_artifacts")["status"] == "skipped"


def test_knowledge_point_coverage_skipped_when_no_expectation() -> None:
    case = copy.deepcopy(BASE_CASE)
    case["expected_knowledge_points"] = []
    report = run_rules(_input(case=case))
    assert _rule(report, "knowledge_points")["status"] == "skipped"


def test_duplicate_messages_are_flagged() -> None:
    first = GOOD_TEXT
    second = GOOD_TEXT.replace("。", "，")
    report = run_rules(
        _input(
            messages=[
                {"agent_id": "alex", "content": first},
                {"agent_id": "mia", "content": second},
            ]
        )
    )
    rule = _rule(report, "no_duplicate")
    assert rule["status"] == "failed"
    assert rule["detail"]["duplicate_pairs"]
    assert "collaboration_error" in report["failure_labels"]


def test_single_message_skips_duplicate_rule() -> None:
    report = run_rules(_input())
    assert _rule(report, "no_duplicate")["status"] == "skipped"


def test_tool_error_is_reported() -> None:
    report = run_rules(
        _input(tool_trace=[{"name": "calculator", "status": "error", "error": "boom"}])
    )
    rule = _rule(report, "tool_results")
    assert rule["status"] == "failed"
    assert "tool_error" in report["failure_labels"]


def test_no_tool_call_skips_tool_rule() -> None:
    report = run_rules(_input())
    assert _rule(report, "tool_results")["status"] == "skipped"


def test_code_artifact_requires_code_block() -> None:
    case = copy.deepcopy(BASE_CASE)
    case["expected_artifacts"] = ["code", "explanation"]
    without_code = run_rules(_input(case=case, actual_output=GOOD_TEXT))
    assert _rule(without_code, "code_formula_format")["status"] == "failed"
    with_code = run_rules(
        _input(case=case, actual_output=GOOD_TEXT + "\n```python\nprint(1)\n```")
    )
    assert _rule(with_code, "code_formula_format")["status"] == "passed"


def test_formula_and_diagram_artifacts_detected() -> None:
    case = copy.deepcopy(BASE_CASE)
    case["expected_artifacts"] = ["formula", "diagram"]
    text = GOOD_TEXT + "公式：y=f'(x0)(x-x0)+y0，图形中切线斜率为 f'(x0)。"
    report = run_rules(_input(case=case, actual_output=text))
    assert _rule(report, "code_formula_format")["status"] == "passed"


def test_plan_mismatch_is_reported() -> None:
    plan = copy.deepcopy(GOOD_PLAN)
    plan["problem_type"] = "calculation"
    report = run_rules(_input(actual_plan=plan))
    rule = _rule(report, "plan_consistency")
    assert rule["status"] == "failed"
    assert "planning_error" in report["failure_labels"]


def test_plan_missing_is_skipped() -> None:
    report = run_rules(_input(actual_plan=None))
    assert _rule(report, "plan_consistency")["status"] == "skipped"


def test_plan_with_agent_outside_expectation_fails() -> None:
    plan = copy.deepcopy(GOOD_PLAN)
    plan["agents"].append({"agent_id": "ethan"})
    report = run_rules(_input(actual_plan=plan))
    assert _rule(report, "plan_consistency")["status"] == "failed"


def test_citation_page_outside_whitelist_fails() -> None:
    report = run_rules(_input(available_pages=[14], actual_output=GOOD_TEXT + "见第 15 页。"))
    rule = _rule(report, "citation_pages")
    assert rule["status"] == "failed"
    assert rule["detail"]["cited"] == [15]
    assert "knowledge_error" in report["failure_labels"]


def test_citation_inside_whitelist_passes() -> None:
    report = run_rules(_input(available_pages=[14], actual_output=GOOD_TEXT + "见第 14 页。"))
    assert _rule(report, "citation_pages")["status"] == "passed"


def test_citation_skipped_without_whitelist_and_needs_review() -> None:
    report = run_rules(_input())
    rule = _rule(report, "citation_pages")
    assert rule["status"] == "skipped"
    assert rule["requires_human_review"] is True


def test_forbidden_keyword_hit_fails() -> None:
    case = copy.deepcopy(BASE_CASE)
    case["forbidden_keywords"] = ["导数就是平均变化率"]
    report = run_rules(
        _input(case=case, actual_output=GOOD_TEXT + "所以导数就是平均变化率。")
    )
    rule = _rule(report, "forbidden_keywords")
    assert rule["status"] == "failed"
    assert "knowledge_error" in report["failure_labels"]


def test_forbidden_without_keywords_needs_human_review() -> None:
    report = run_rules(_input())
    rule = _rule(report, "forbidden_keywords")
    assert rule["status"] == "skipped"
    assert rule["requires_human_review"] is True


def test_skipped_rules_are_excluded_from_denominator() -> None:
    report = run_rules(_input())
    applicable = [item for item in report["rules"] if item["status"] != "skipped"]
    assert report["applicable_max"] == sum(item["weight"] for item in applicable)
    assert report["applicable_max"] < 100
    assert report["total_score"] == 100


def test_labels_cover_all_rules() -> None:
    assert set(RULE_LABELS) == set(RULE_WEIGHTS)
    assert set(RULE_LABELS.values()) <= {
        "knowledge_error",
        "retrieval_miss",
        "planning_error",
        "agent_selection_error",
        "tool_error",
        "memory_error",
        "collaboration_error",
        "format_error",
        "budget_or_latency",
    }


def test_long_answer_point_tolerates_synonym_wording() -> None:
    case = copy.deepcopy(BASE_CASE)
    case["expected_answer_points"] = ["任意小的 ε", "邻域内接近"]
    text = (
        "对手给出任意小的误差容忍 ε>0，你必须交出一个 δ>0，"
        "保证 x 落在 δ 邻域内并接近 L；这就是极限的直观含义。" * 3
    )
    report = run_rules(_input(case=case, actual_output=text))
    rule = _rule(report, "answer_points")
    assert rule["status"] == "passed"
    assert rule["detail"]["ratio"] == 1.0


def test_short_answer_point_stays_strict() -> None:
    case = copy.deepcopy(BASE_CASE)
    case["expected_answer_points"] = ["存在 δ"]
    text = "对手给出 ε>0，你交出一个 δ>0 即可，这已经足够说明问题。" * 3
    report = run_rules(_input(case=case, actual_output=text))
    rule = _rule(report, "answer_points")
    assert rule["status"] == "failed"
    assert rule["detail"]["ratio"] == 0.0
