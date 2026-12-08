"""第六轮 S1：测试集与 Schema 校验。"""

from __future__ import annotations

import copy
import json

import pytest

from evaluation.loader import (
    CASE_FILES,
    category_counts,
    compute_test_set_version,
    dataset_summary,
    load_all_cases,
    load_cases_by_category,
    validate_dataset,
)
from evaluation.schema import (
    CATEGORIES,
    InvalidCaseError,
    validate_case,
)

CASES = load_all_cases()


def test_dataset_total_matches_spec() -> None:
    assert len(CASES) == 280


def test_category_counts_match_spec() -> None:
    counts = category_counts(CASES)
    expected = {
        "课程知识教学": 44,
        "动态教学策略": 44,
        "教学材料生成": 32,
        "先修知识与知识关联": 45,
        "个性化教学与错误诊断": 43,
        "多 Agent 协作与连续学习": 44,
        "Agent 成长与回归": 28,
    }
    assert counts == expected


def test_case_ids_unique_and_prefixed() -> None:
    ids = [case["case_id"] for case in CASES]
    assert len(ids) == len(set(ids))
    for case in CASES:
        prefix = CATEGORIES[case["category"]][0]
        assert case["case_id"].startswith(f"{prefix}-")


def test_dataset_passes_validation() -> None:
    assert validate_dataset(CASES) == []


def test_cases_grouped_by_category() -> None:
    grouped = load_cases_by_category()
    assert set(grouped) == set(CASE_FILES)
    for category, items in grouped.items():
        assert items, f"{category} 没有用例"
        assert all(case["category"] == category for case in items)


def test_test_set_version_is_stable() -> None:
    first = compute_test_set_version(CASES)
    second = compute_test_set_version(list(reversed(CASES)))
    assert first == second
    assert len(first) == 64
    assert dataset_summary(CASES)["version"] == first


def test_test_set_version_changes_with_content() -> None:
    mutated = copy.deepcopy(CASES)
    mutated[0]["user_input"] = mutated[0]["user_input"] + "（变更）"
    assert compute_test_set_version(mutated) != compute_test_set_version(CASES)


def test_every_case_has_required_fields() -> None:
    required = {
        "case_id",
        "category",
        "course_profile",
        "context",
        "user_input",
        "expected_problem_type",
        "expected_strategies",
        "expected_prerequisites",
        "expected_knowledge_points",
        "expected_agents",
        "expected_artifacts",
        "expected_answer_points",
        "forbidden_behaviors",
        "scoring_rubric",
        "difficulty",
        "source",
        "tags",
        "actual_output",
        "actual_plan",
        "tool_trace",
        "scores",
        "failure_labels",
        "review_status",
    }
    for case in CASES:
        assert required <= set(case), case["case_id"]
        assert case["review_status"] == "pending"
        assert case["actual_output"] is None


def test_missing_field_is_rejected() -> None:
    case = copy.deepcopy(CASES[0])
    case.pop("scoring_rubric")
    errors = validate_case(case)
    assert any("缺少必需字段" in error for error in errors)


def test_rubric_must_sum_to_100() -> None:
    case = copy.deepcopy(CASES[0])
    case["scoring_rubric"] = {"knowledge_accuracy": 40, "clarity": 20}
    assert any("100" in error for error in validate_case(case))


def test_rubric_unknown_dimension_is_rejected() -> None:
    case = copy.deepcopy(CASES[0])
    case["scoring_rubric"] = {"vibes": 100}
    assert any("未定义维度" in error for error in validate_case(case))


def test_unknown_context_key_is_rejected() -> None:
    case = copy.deepcopy(CASES[0])
    case["context"]["mystery"] = 1
    assert any("未定义字段" in error for error in validate_case(case))


def test_classroom_scene_requires_ppt_page() -> None:
    case = copy.deepcopy(CASES[0])
    case["context"]["scene"] = "classroom"
    case["context"]["ppt_page"] = None
    assert any("PPT" in error for error in validate_case(case))


def test_unknown_agent_is_rejected() -> None:
    case = copy.deepcopy(CASES[0])
    case["expected_agents"] = ["alex", "frank"]
    assert any("未注册 Agent" in error for error in validate_case(case))


def test_forbidden_keywords_must_be_string_list() -> None:
    case = copy.deepcopy(CASES[0])
    case["forbidden_keywords"] = "导数就是平均变化率"
    assert any("forbidden_keywords" in error for error in validate_case(case))
    case["forbidden_keywords"] = ["导数就是平均变化率"]
    assert validate_case(case) == []


def test_unknown_case_file_is_rejected(tmp_path) -> None:
    (tmp_path / "mystery.json").write_text("[]", encoding="utf-8")
    with pytest.raises(InvalidCaseError):
        load_all_cases(tmp_path)


def test_duplicate_case_id_is_rejected(tmp_path) -> None:
    payload = [CASES[0], CASES[0]]
    (tmp_path / CASE_FILES["课程知识教学"]).write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )
    with pytest.raises(InvalidCaseError):
        load_all_cases(tmp_path)


def test_category_mismatch_with_file_is_rejected(tmp_path) -> None:
    case = copy.deepcopy(CASES[0])
    case["category"] = "动态教学策略"
    case["case_id"] = "DS-901"
    (tmp_path / CASE_FILES["课程知识教学"]).write_text(
        json.dumps([case], ensure_ascii=False), encoding="utf-8"
    )
    with pytest.raises(InvalidCaseError):
        load_all_cases(tmp_path)
