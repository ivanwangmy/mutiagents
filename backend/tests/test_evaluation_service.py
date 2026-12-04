"""第五轮 S5：评估记录、版本快照与候选经验转化测试。"""

from __future__ import annotations

import asyncio

from app.memory import layers
from app.services import evaluation_service as service
from tests.test_memory_layers import layer_env  # noqa: F401


def _run(coro):
    return asyncio.run(coro)


async def _snapshot(factory, layer_env: dict, label: str, test_set: str):
    async with factory() as session:
        return await service.create_version_snapshot(
            session,
            school_id=layer_env["school_id"],
            label=label,
            test_set_version=test_set,
            created_by=layer_env["teacher_id"],
        )


def test_version_snapshot_is_complete_and_rollback_is_manual(layer_env: dict) -> None:
    factory = layer_env["session_factory"]
    first = _run(_snapshot(factory, layer_env, "baseline", "r5-12"))
    second = _run(_snapshot(factory, layer_env, "candidate", "r5-13"))

    payload = first.payload
    assert set(payload["prompts"]) == {"alex", "mia", "ethan"}
    assert payload["prompts"]["alex"]["content"]
    assert set(payload["models"]) == {"alex", "mia", "ethan"}
    assert payload["planner"]["version"]
    assert payload["tools"]
    assert "active_count" in payload["experience"]
    assert payload["test_set"]["version"] == "r5-12"
    assert set(payload["component_hashes"]) == {
        "prompts",
        "models",
        "planner",
        "tools",
        "experience",
        "test_set",
    }
    assert first.snapshot_hash != second.snapshot_hash

    async def _diff():
        async with factory() as session:
            return await service.diff_snapshots(
                session,
                old_snapshot_id=first.id,
                new_snapshot_id=second.id,
            )

    diff = _run(_diff())
    assert "test_set" in diff["changed"]

    async def _plan():
        async with factory() as session:
            return await service.rollback_plan(session, snapshot_id=first.id)

    plan = _run(_plan())
    assert plan["auto_apply"] is False
    assert plan["requires_human_review"] is True
    assert plan["components"]["prompts"]["alex"]["content"]
    assert "不会自动修改" in plan["message"]


def test_failed_evaluation_records_labels_and_candidate(layer_env: dict) -> None:
    factory = layer_env["session_factory"]
    snapshot = _run(_snapshot(factory, layer_env, "failed-run", "r5-12"))

    async def _evaluate():
        async with factory() as session:
            return await service.create_evaluation(
                session,
                school_id=layer_env["school_id"],
                course_id=layer_env["course_id"],
                case_id="Q-01",
                case_title="图形题失败",
                source="e2e",
                status="failed",
                quality_report={"issues": [{"code": "artifact_invalid"}]},
                plan={
                    "knowledge_points": [layer_env["p1"]],
                    "strategies": ["graphical_analysis", "conceptual_explanation"],
                    "agents": [{"agent_id": "alex"}, {"agent_id": "mia"}],
                },
                messages=[
                    {"agent_id": "alex", "content": "根据课件 [p99] 的结论。"}
                ],
                tool_calls=[{"name": "data_visualization", "status": "passed"}],
                stop_reason="completed",
                version_snapshot_id=snapshot.id,
                created_by=layer_env["teacher_id"],
            )

    record = _run(_evaluate())
    assert record.passed is False
    assert "knowledge_error" in record.failure_labels
    assert record.suggestions
    assert all(item["auto_apply"] is False for item in record.suggestions)
    assert record.version_snapshot_id == snapshot.id

    async def _candidate():
        async with factory() as session:
            return await service.create_candidate_from_evaluation(
                session, record, created_by=layer_env["teacher_id"]
            )

    candidate = _run(_candidate())
    assert candidate is not None
    assert candidate.status == "candidate"
    assert candidate.validation_count == 0
    assert candidate.source_case_id == "Q-01"
    assert candidate.recommended_strategies == [
        "graphical_analysis",
        "conceptual_explanation",
    ]
    assert candidate.recommended_agents == ["alex", "mia"]
    assert candidate.problem_pattern

    async def _layer():
        async with factory() as session:
            return await layers.evaluation_layer(
                session,
                school_id=layer_env["school_id"],
                course_id=layer_env["course_id"],
            )

    layer = _run(_layer())
    assert layer["available"] is True
    assert layer["count"] >= 1
    assert layer["items"][0]["failure_labels"]


def test_passed_evaluation_creates_no_candidate(layer_env: dict) -> None:
    factory = layer_env["session_factory"]

    async def _evaluate():
        async with factory() as session:
            return await service.create_evaluation(
                session,
                school_id=layer_env["school_id"],
                course_id=layer_env["course_id"],
                case_id="Q-02",
                status="passed",
                quality_report={"issues": []},
                plan={"knowledge_points": [layer_env["p1"]]},
            )

    record = _run(_evaluate())
    assert record.passed is True
    assert record.failure_labels == []

    async def _candidate():
        async with factory() as session:
            return await service.create_candidate_from_evaluation(session, record)

    assert _run(_candidate()) is None


def test_evaluation_layer_isolated_by_course(layer_env: dict) -> None:
    factory = layer_env["session_factory"]

    async def _evaluate():
        async with factory() as session:
            return await service.create_evaluation(
                session,
                school_id=layer_env["school_id"],
                course_id=layer_env["course_id"],
                case_id="Q-03",
                status="passed",
                quality_report={"issues": []},
            )

    _run(_evaluate())

    async def _other_course():
        async with factory() as session:
            return await layers.evaluation_layer(
                session,
                school_id=layer_env["school_id"],
                course_id=layer_env["other_course_id"],
            )

    assert _run(_other_course())["count"] == 0
