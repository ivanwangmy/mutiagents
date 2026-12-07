"""第六轮 S4：评测落库与 Harness 辅助函数。"""

from __future__ import annotations

import asyncio
import copy
from unittest.mock import AsyncMock, Mock
import pytest

from app.models import EvaluationRecord, Message, TaskEvent
from evaluation.loader import load_all_cases
from evaluation.runner import (
    HarnessContext,
    blocked_reason,
    collect_messages,
    collect_tool_trace,
    collect_model_diagnostics,
    unscored_task_failure,
    join_output,
    mock_answer,
    _ScriptedProvider,
)
from evaluation.store import list_case_results, save_case_result
from tests.test_memory_layers import layer_env  # noqa: F401

CASE = copy.deepcopy(
    next(case for case in load_all_cases() if case["case_id"] == "KT-001")
)


def test_operational_failure_is_unscored_and_keeps_diagnostics() -> None:
    rules, judge = unscored_task_failure()
    assert rules.get("total_score") is None
    assert rules["failure_labels"] == []
    assert judge["weighted_score"] is None
    assert judge["reason"] == "task_failed"
    attempt = {"attempt": 1, "phase": "complete", "outcome": "failed", "status_code": 401}
    events = [TaskEvent(event_type="model_call_diagnostics", conversation_id="c1", payload={"attempts": [attempt]})]
    assert collect_model_diagnostics(events) == [attempt]


@pytest.mark.parametrize("task_status", ["failed", "completed"])
def test_failed_provider_call_is_persisted_without_invoking_quality_scorers(layer_env, monkeypatch, task_status) -> None:
    from datetime import datetime, timezone
    from app.events import broker as broker_module
    from app.model.diagnostics import record_model_attempt
    from app.model.base import ModelError
    from app.models import TaskExecution
    from app.services import task_service
    from evaluation import runner

    factory = layer_env["session_factory"]
    for module in (runner, task_service, broker_module):
        monkeypatch.setattr(module, "SessionLocal", factory)
    fake_provider = AsyncMock()
    fake_provider.complete.side_effect = ModelError("模型鉴权失败", kind="auth_error")

    async def fail_inner(task_id, resume=False):
        # Replace only execution with a fake Provider; exercise the real capture,
        # task event persistence, Harness skip-scoring and evaluation store paths.
        try:
            await fake_provider.complete([])
        except ModelError as exc:
            record_model_attempt({"call_id": "failed-call", "provider": "ark", "model": "ep-test",
                "phase": "complete", "attempt": 1, "outcome": "failed", "error_kind": exc.kind,
                "status_code": 401, "latency_ms": 12, "retry": False})
            async with factory() as db:
                task = await db.get(TaskExecution, task_id)
                task.status, task.stop_reason, task.error = task_status, exc.kind, str(exc)
                task.finished_at = datetime.now(timezone.utc)
                await db.commit()
    monkeypatch.setattr(task_service, "_run_task_with_diagnostics", fail_inner)
    monkeypatch.setattr(runner, "blocked_reason", lambda *args: None)
    rules, judge = Mock(side_effect=AssertionError("must not score failed answer")), AsyncMock()
    monkeypatch.setattr(runner, "run_rules", rules)
    monkeypatch.setattr(runner, "evaluate_with_judge", judge)

    async def exercise():
        result = await runner.run_case(CASE, runner.RunOptions(mode="real", judge=True, keep_data=True))
        async with factory() as db:
            row = await db.get(EvaluationRecord, result["evaluation_id"])
        return result, row

    result, row = _run(exercise())
    rules.assert_not_called()
    judge.assert_not_awaited()
    fake_provider.complete.assert_awaited_once()
    assert result["status"] == row.status == "failed"
    assert result["task_status"] == task_status
    assert result["operational_failure_reason"] == "auth_error"
    assert result["rule_total_score"] is None and result["judge_score"] is None
    assert result["failure_labels"] == []
    assert result["model_diagnostics"][0]["status_code"] == 401
    assert row.metrics["model_diagnostics"] == result["model_diagnostics"]
    assert row.metrics["judge_status"] == "skipped"


def test_recovered_calls_do_not_suppress_quality_scoring() -> None:
    from evaluation.runner import final_failed_model_calls
    assert final_failed_model_calls([
        {"call_id": "a", "attempt": 1, "outcome": "failed"},
        {"call_id": "a", "attempt": 2, "outcome": "success"},
    ]) == []

RULE_OK = {
    "total_score": 100,
    "passed": True,
    "failure_labels": [],
    "review_required": False,
    "summary": {"passed": 9, "failed": 0, "skipped": 2},
}
JUDGE_OK = {
    "status": "scored",
    "weighted_score": 88.0,
    "scores": {"knowledge_accuracy": 5},
    "usage": {"prompt_tokens": 120, "completion_tokens": 60},
}


def _run(coro):
    return asyncio.run(coro)


def _context(env: dict) -> HarnessContext:
    return HarnessContext(
        school_id=env["school_id"],
        student_id=env["student_id"],
        teacher_id=env.get("teacher_id"),
        course_id=env["course_id"],
        course_name="微观经济学",
    )


def test_save_case_result_persists_all_case_fields(layer_env: dict) -> None:
    async def _save():
        async with layer_env["session_factory"]() as db:
            return await save_case_result(
                db,
                school_id=layer_env["school_id"],
                case=CASE,
                mode="mock",
                status="completed",
                actual_plan={"problem_type": "concept_explanation"},
                actual_output="导数就是切线斜率。",
                messages=[{"agent_id": "alex", "content": "导数就是切线斜率。"}],
                tool_trace=[{"name": "calculator", "ok": True}],
                rule_report=RULE_OK,
                judge_result=JUDGE_OK,
                model_diagnostics=[{"call_id": "test-call", "attempt": 1, "outcome": "success", "latency_ms": 12}],
                latency_ms=1234,
                version_set={"planner": "hash"},
                model_name="mock-scripted",
                prompt_tokens=321,
                completion_tokens=45,
            )

    row = _run(_save())
    assert row.category == "课程知识教学"
    assert row.mode == "mock"
    assert row.actual_output == "导数就是切线斜率。"
    assert row.actual_plan == {"problem_type": "concept_explanation"}
    assert row.tool_trace == [{"name": "calculator", "ok": True}]
    assert row.rule_scores["total_score"] == 100
    assert row.judge_scores["weighted_score"] == 88.0
    assert row.review_status == "pending"
    assert row.version_set == {"planner": "hash"}
    assert row.model_name == "mock-scripted"
    assert row.latency_ms == 1234
    assert row.prompt_tokens == 321
    assert row.completion_tokens == 45
    assert row.status == "completed"
    assert row.passed is True
    assert row.failure_labels == []
    assert row.metrics["model_diagnostics"][0]["call_id"] == "test-call"


def test_rule_failure_marks_record_not_passed(layer_env: dict) -> None:
    async def _save():
        async with layer_env["session_factory"]() as db:
            return await save_case_result(
                db,
                school_id=layer_env["school_id"],
                case=CASE,
                mode="real",
                status="completed",
                actual_plan=None,
                actual_output="",
                messages=[],
                tool_trace=[],
                rule_report={
                    "total_score": 45,
                    "failure_labels": ["format_error", "knowledge_error"],
                    "review_required": True,
                    "summary": {"failed": 2, "skipped": 0},
                },
                judge_result={"status": "judge_failed", "error": "bad json"},
            )

    row = _run(_save())
    assert row.passed is False
    assert row.failure_labels == ["format_error", "knowledge_error"]
    assert row.mode == "real"


def test_blocked_case_is_not_passed(layer_env: dict) -> None:
    async def _save():
        async with layer_env["session_factory"]() as db:
            return await save_case_result(
                db,
                school_id=layer_env["school_id"],
                case=CASE,
                mode="real",
                status="blocked",
                actual_plan=None,
                actual_output="",
                messages=[],
                tool_trace=[],
                rule_report={"failure_labels": ["blocked"]},
                judge_result={"status": "blocked", "reason": "classroom_scene"},
                notes="classroom_scene_requires_real_presentation",
            )

    row = _run(_save())
    assert row.status == "blocked"
    assert row.passed is False
    assert "blocked" in row.failure_labels


def test_list_case_results_filters_mode(layer_env: dict) -> None:
    async def _prepare():
        async with layer_env["session_factory"]() as db:
            for mode in ("mock", "real"):
                await save_case_result(
                    db,
                    school_id=layer_env["school_id"],
                    case=CASE,
                    mode=mode,
                    status="completed",
                    actual_plan=None,
                    actual_output="x",
                    messages=[],
                    tool_trace=[],
                    rule_report=RULE_OK,
                    judge_result=JUDGE_OK,
                )

    async def _list():
        async with layer_env["session_factory"]() as db:
            mock_rows = await list_case_results(
                db, school_id=layer_env["school_id"], mode="mock"
            )
            all_rows = await list_case_results(
                db, school_id=layer_env["school_id"]
            )
            return mock_rows, all_rows

    _run(_prepare())
    mock_rows, all_rows = _run(_list())
    assert [row.mode for row in mock_rows] == ["mock"]
    assert {row.mode for row in all_rows} == {"mock", "real"}
    assert all(isinstance(row, EvaluationRecord) for row in all_rows)


def test_collect_messages_keeps_only_agent_speakers() -> None:
    rows = [
        Message(
            conversation_id="c1",
            sender_type="user",
            sender_agent_id=None,
            message_type="question",
            content="问题",
        ),
        Message(
            conversation_id="c1",
            sender_type="agent",
            sender_agent_id="alex",
            message_type="response",
            content="回答",
        ),
    ]
    messages = collect_messages(rows)
    assert messages == [
        {"agent_id": "alex", "message_type": "response", "content": "回答", "meta": {}}
    ]


def test_collect_tool_trace_reads_only_tool_events() -> None:
    events = [
        TaskEvent(
            event_type="tool_completed",
            conversation_id="c1",
            task_id="t1",
            agent_id="mia",
            payload={"tool": "calculator", "ok": True, "duration_ms": 12, "call_id": "x"},
        ),
        TaskEvent(
            event_type="tool_failed",
            conversation_id="c1",
            task_id="t1",
            agent_id="mia",
            payload={"tool": "web_search", "ok": False, "error": "timeout"},
        ),
        TaskEvent(
            event_type="agent_message",
            conversation_id="c1",
            task_id="t1",
            payload={"content": "不应计入工具轨迹"},
        ),
    ]
    trace = collect_tool_trace(events)
    assert [item["name"] for item in trace] == ["calculator", "web_search"]
    assert trace[0]["ok"] is True
    assert trace[1]["ok"] is False
    assert trace[1]["error"] == "timeout"


def test_join_output_labels_each_speaker() -> None:
    text = join_output(
        [
            {"agent_id": "alex", "content": "第一段"},
            {"agent_id": "mia", "content": "第二段"},
            {"agent_id": "ethan", "content": "  "},
        ]
    )
    assert text == "【alex】第一段\n\n【mia】第二段"


def test_blocked_reason_for_unsupported_scenes() -> None:
    context = HarnessContext(
        school_id="s", student_id="u", teacher_id=None, course_id=None, course_name=None
    )
    classroom = copy.deepcopy(CASE)
    classroom["context"]["scene"] = "classroom"
    classroom["context"]["ppt_page"] = 1
    assert blocked_reason(classroom, context) == "classroom_scene_requires_real_presentation"
    design = copy.deepcopy(CASE)
    design["context"]["scene"] = "design"
    assert blocked_reason(design, context) == "design_scene_not_wired_to_harness"
    assert blocked_reason(CASE, context) is None


def test_mock_answer_is_labeled_and_uses_expected_points() -> None:
    text = mock_answer(CASE)
    assert "mock 模式脚本化输出" in text
    assert "导数的几何意义" in text
    assert "切线斜率" in text


def test_scripted_provider_supports_single_agent_streaming() -> None:
    async def _collect():
        return [chunk async for chunk in _ScriptedProvider("mock answer").stream([])]

    chunks = _run(_collect())
    assert [chunk.type for chunk in chunks] == ["text", "done"]
    assert chunks[0].text == "mock answer"
