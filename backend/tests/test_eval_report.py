"""第六轮 S5：汇总、分类得分、失败 diff 与回归判定。"""

from __future__ import annotations

import copy

from evaluation.report import (
    compare_runs,
    outcome,
    render_markdown,
    score_of,
    summarize_run,
)


def _case(
    case_id: str,
    *,
    category: str = "课程知识教学",
    status: str = "completed",
    rule: float | None = 90,
    judge: float | None = None,
    labels: list[str] | None = None,
    latency: int | None = 1000,
    prompt: int = 100,
    completion: int = 50,
    tools: int = 2,
) -> dict:
    return {
        "case_id": case_id,
        "category": category,
        "status": status,
        "rule_total_score": rule,
        "judge_status": "scored" if judge is not None else "skipped",
        "judge_score": judge,
        "failure_labels": labels or [],
        "latency_ms": latency,
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "tool_calls": tools,
    }


def _run(results: list[dict], *, mode: str = "mock") -> dict:
    return {
        "mode": mode,
        "test_set_version": "v1",
        "generated_at": "2026-12-04T00:00:00+00:00",
        "results": results,
    }


def test_summary_counts_and_averages_exclude_blocked() -> None:
    summary = summarize_run(
        _run(
            [
                _case("KT-001", rule=90),
                _case("KT-002", rule=80),
                _case("KT-003", status="blocked", rule=None, latency=None),
            ]
        )
    )
    overall = summary["overall"]
    assert overall["count"] == 3
    assert overall["passed"] == 2
    assert overall["blocked"] == 1
    assert overall["avg_score"] == 85.0
    assert overall["avg_latency_ms"] == 1000.0
    assert summary["blocked_cases"] == ["KT-003"]
    assert summary["failure_labels"] == {}


def test_summary_prefers_independent_judge_score() -> None:
    summary = summarize_run(_run([_case("KT-001", rule=90, judge=72)]))
    assert summary["overall"]["avg_score"] == 72.0
    assert summary["overall"]["avg_rule_score"] == 90.0
    assert summary["overall"]["avg_judge_score"] == 72.0
    assert score_of(_case("KT-001", judge=72)) == (72.0, "judge")


def test_operational_failure_does_not_lower_answer_quality_even_in_historical_data() -> None:
    failed = _case("CO-004", status="failed", rule=13)
    report = summarize_run(_run([_case("KT-001", judge=80), failed]))
    assert score_of(failed) == (None, "operational_failure")
    assert report["overall"]["avg_score"] == 80
    assert report["overall"]["avg_rule_score"] == 90
    assert report["overall"]["operational_failed"] == 1
    assert report["overall"]["execution_success_rate"] == 0.5


def test_failed_case_detection() -> None:
    assert outcome(_case("A")) == "passed"
    assert outcome(_case("B", labels=["format_error"])) == "failed"
    assert outcome(_case("C", status="failed")) == "failed"
    assert outcome(_case("D", status="blocked")) == "blocked"


def test_category_regression_when_drop_exceeds_five() -> None:
    old = _run([_case("KT-001", rule=90), _case("KT-002", rule=90)])
    new = _run([_case("KT-001", rule=84), _case("KT-002", rule=84)])
    report = compare_runs(old, new)
    assert report["categories"]["课程知识教学"]["delta"] == -6.0
    assert report["categories"]["课程知识教学"]["regressed"] is True
    assert report["regressed_categories"] == ["课程知识教学"]
    assert report["verdict"] == "regression"


def test_drop_of_exactly_five_is_not_regression() -> None:
    old = _run([_case("KT-001", rule=90)])
    new = _run([_case("KT-001", rule=85)])
    report = compare_runs(old, new)
    assert report["categories"]["课程知识教学"]["delta"] == -5.0
    assert report["categories"]["课程知识教学"]["regressed"] is False
    assert report["verdict"] == "stable"


def test_new_failure_triggers_regression_even_if_average_rises() -> None:
    old = _run([_case("KT-001", rule=80), _case("KT-002", rule=80)])
    new = _run(
        [
            _case("KT-001", rule=95),
            _case("KT-002", rule=95),
            _case("KT-003", rule=40, labels=["knowledge_error"]),
        ]
    )
    report = compare_runs(old, new)
    assert report["new_failures"] == ["KT-003"]
    assert report["verdict"] == "regression"


def test_fixed_case_counts_as_improvement() -> None:
    old = _run([_case("KT-001", rule=50, labels=["format_error"])])
    new = _run([_case("KT-001", rule=88)])
    report = compare_runs(old, new)
    assert report["fixed_cases"] == ["KT-001"]
    assert report["new_failures"] == []
    assert report["verdict"] == "improved"


def test_cost_and_efficiency_diff() -> None:
    old = _run([_case("KT-001", latency=1000, prompt=100, completion=50, tools=2)])
    new = _run([_case("KT-001", latency=4000, prompt=300, completion=120, tools=5)])
    report = compare_runs(old, new)
    assert report["cost"]["avg_latency_ms"] == {"old": 1000.0, "new": 4000.0}
    assert report["cost"]["avg_prompt_tokens"] == {"old": 100.0, "new": 300.0}
    assert report["cost"]["avg_completion_tokens"] == {"old": 50.0, "new": 120.0}
    assert report["cost"]["avg_tool_calls"] == {"old": 2.0, "new": 5.0}


def test_basis_mismatch_is_flagged() -> None:
    old = _run([_case("KT-001", rule=90)])
    new = _run([_case("KT-001", rule=90, judge=88)])
    report = compare_runs(old, new)
    assert report["basis"] == {"old": ["rule"], "new": ["judge"]}
    assert report["basis_mismatch"] is True


def test_added_and_removed_cases_are_listed() -> None:
    old = _run([_case("KT-001"), _case("KT-002")])
    new = _run([_case("KT-001"), _case("KT-009")])
    report = compare_runs(old, new)
    assert report["added_cases"] == ["KT-009"]
    assert report["removed_cases"] == ["KT-002"]


def test_markdown_contains_required_sections() -> None:
    old = _run([_case("KT-001", rule=90)])
    new = _run([_case("KT-001", rule=80), _case("KT-002", labels=["format_error"])])
    markdown = render_markdown(compare_runs(old, new))
    for heading in (
        "# AGENT_REGRESSION_REPORT",
        "## 1. 分类得分",
        "## 2. 失败用例变化",
        "## 3. 成本与效率",
        "## 4. 未执行用例",
        "## 5. 结论",
    ):
        assert heading in markdown
    assert "KT-002" in markdown
    assert "regression" in markdown


def test_empty_summary_does_not_crash() -> None:
    summary = summarize_run({"results": []})
    assert summary["overall"]["count"] == 0
    assert summary["overall"]["avg_score"] is None
    report = compare_runs({"results": []}, {"results": []})
    assert report["verdict"] == "stable"
    assert report["overall_delta"] is None


def test_recovered_and_failed_calls_are_reported_separately_from_quality() -> None:
    report = summarize_run({"results": [
        {"status": "completed", "rule_total_score": 90, "failure_labels": [], "model_diagnostics": [
            {"call_id": "a", "attempt": 1, "outcome": "failed"},
            {"call_id": "a", "attempt": 2, "outcome": "success"}]},
        {"status": "failed", "stop_reason": "auth_error", "rule_total_score": 0, "model_diagnostics": [
            {"call_id": "b", "attempt": 1, "outcome": "failed"}]}
    ]})["overall"]
    assert report["model_attempts_observed"] == 3
    assert report["model_calls_observed"] == 2
    assert report["model_calls_recovered"] == report["model_calls_failed"] == 1
    assert report["operational_failed"] == 1 and report["quality_failed"] == 0
    assert report["operational_failure_reasons"] == {"auth_error": 1}
    assert report["avg_score"] == 90
