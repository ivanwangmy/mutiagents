"""第五轮 S5：9 类失败归因规则测试。"""

from __future__ import annotations

import pytest

from app.agents.registry import registry
from app.services.failure_attribution import FAILURE_LABELS, attribute_failure


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        (
            {"quality_report": {"issues": [{"code": "artifact_invalid"}]}},
            "knowledge_error",
        ),
        (
            {"plan": {"warnings": ["knowledge_points_unidentified"]}},
            "retrieval_miss",
        ),
        ({"plan": {"scheduler_fallback": True}}, "planning_error"),
        (
            {
                "plan": {"agents": [{"agent_id": "alex"}]},
                "messages": [{"agent_id": "ethan", "content": "越权发言" * 10}],
            },
            "agent_selection_error",
        ),
        (
            {"tool_calls": [{"name": "calculator", "status": "failed"}]},
            "tool_error",
        ),
        ({"memory_failures": ["student_memory_read_failed"]}, "memory_error"),
        (
            {
                "messages": [
                    {"agent_id": "alex", "content": "完全相同的一段解释内容。" * 5},
                    {"agent_id": "mia", "content": "完全相同的一段解释内容。" * 5},
                ]
            },
            "collaboration_error",
        ),
        (
            {"quality_report": {"issues": [{"code": "knowledge_citation_missing"}]}},
            "format_error",
        ),
        ({"stop_reason": "budget_exceeded"}, "budget_or_latency"),
    ],
)
def test_nine_failure_labels_are_reachable(kwargs: dict, expected: str) -> None:
    result = attribute_failure(status="failed", **kwargs)
    codes = {item["code"] for item in result["labels"]}
    assert expected in codes
    assert result["primary"]
    assert all(item["requires_human_review"] for item in result["suggestions"])
    assert all(item["auto_apply"] is False for item in result["suggestions"])
    assert result["auto_apply"] is False


def test_failure_labels_are_stable_and_complete() -> None:
    assert len(FAILURE_LABELS) == 9
    assert len(set(FAILURE_LABELS)) == 9


def test_passed_case_has_no_failure_labels() -> None:
    result = attribute_failure(status="completed", quality_report={"issues": []})
    assert result["labels"] == []
    assert result["primary"] is None
    assert result["needs_manual_review"] is False


def test_unknown_failure_requires_manual_review() -> None:
    result = attribute_failure(
        status="failed",
        messages=[{"agent_id": "alex", "content": "这是一段没有触发任何规则的真实发言内容。"}],
    )
    assert result["labels"] == []
    assert result["needs_manual_review"] is True
    assert "人工复核" in result["summary"]


def test_attribution_never_mutates_agent_config() -> None:
    before_prompt = registry.get("alex").system_prompt
    before_tools = {item.name for item in registry.get("alex").tool_permissions}
    attribute_failure(
        status="failed",
        quality_report={"issues": [{"code": "artifact_invalid"}]},
        plan={"scheduler_fallback": True},
        messages=[{"agent_id": "alex", "content": "内容"}],
    )
    assert registry.get("alex").system_prompt == before_prompt
    assert {item.name for item in registry.get("alex").tool_permissions} == before_tools
