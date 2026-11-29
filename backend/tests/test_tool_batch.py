from __future__ import annotations

import asyncio
from typing import Any

import pytest

from app.core.budget import plan_model_call
from app.model.base import ToolCallRequest
from app.tools.base import ToolContext, ToolDefinition, ToolResult
from app.tools.executor import ToolExecutor


@pytest.fixture(autouse=True)
def _disable_tool_log_db(monkeypatch: pytest.MonkeyPatch) -> None:
    """工具执行日志落库不属于本组单测范围，避免写入真实数据库。"""

    def _no_session(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("unit test: database disabled")

    monkeypatch.setattr("app.tools.executor.SessionLocal", _no_session)


def _make_tool(
    name: str,
    *,
    handler: Any,
    parallel_safe: bool = True,
    max_retries: int = 0,
) -> ToolDefinition:
    return ToolDefinition(
        name=name,
        description=f"测试工具 {name}",
        parameters={
            "type": "object",
            "properties": {"value": {"type": "integer"}},
            "additionalProperties": True,
        },
        handler=handler,
        timeout_seconds=2.0,
        parallel_safe=parallel_safe,
        max_retries=max_retries,
    )


def _context(max_calls: dict[str, int], total_max_calls: int = 0) -> ToolContext:
    return ToolContext(
        agent_id="alex",
        task_id="t",
        conversation_id="",
        max_calls=max_calls,
        total_max_calls=total_max_calls,
    )


def test_execute_batch_runs_independent_tools_concurrently() -> None:
    started: list[str] = []
    both_started = asyncio.Event()

    async def handler(arguments: dict[str, Any]) -> dict[str, Any]:
        started.append(str(arguments.get("value")))
        if len(started) >= 2:
            both_started.set()
        # 串行执行时第二个永远不会启动，这里会超时失败
        await asyncio.wait_for(both_started.wait(), timeout=1.5)
        return {"value": arguments.get("value")}

    tools = {
        "alpha": _make_tool("alpha", handler=handler),
        "beta": _make_tool("beta", handler=handler),
    }
    calls = [
        ToolCallRequest(id="c1", name="alpha", arguments={"value": 1}),
        ToolCallRequest(id="c2", name="beta", arguments={"value": 2}),
    ]
    results = asyncio.run(
        ToolExecutor().execute_batch(
            calls=calls,
            tools=tools,
            context=_context({"alpha": 1, "beta": 1}),
            task_id=None,
            conversation_id=None,
        )
    )

    assert [item.ok for item in results] == [True, True]
    assert [item.result["value"] for item in results] == [1, 2]
    assert len(started) == 2


def test_execute_batch_serializes_same_tool_and_keeps_order() -> None:
    active = 0
    max_active = 0

    async def handler(arguments: dict[str, Any]) -> dict[str, Any]:
        nonlocal active, max_active
        active += 1
        max_active = max(max_active, active)
        await asyncio.sleep(0.02)
        active -= 1
        return {"value": arguments.get("value")}

    tools = {"alpha": _make_tool("alpha", handler=handler)}
    calls = [
        ToolCallRequest(id="c1", name="alpha", arguments={"value": 1}),
        ToolCallRequest(id="c2", name="alpha", arguments={"value": 2}),
    ]
    results = asyncio.run(
        ToolExecutor().execute_batch(
            calls=calls,
            tools=tools,
            context=_context({"alpha": 2}),
            task_id=None,
            conversation_id=None,
        )
    )

    assert max_active == 1
    assert [item.result["value"] for item in results] == [1, 2]


def test_execute_batch_honors_task_total_call_limit() -> None:
    async def handler(arguments: dict[str, Any]) -> dict[str, Any]:
        return {"value": arguments.get("value")}

    tools = {"alpha": _make_tool("alpha", handler=handler)}
    calls = [
        ToolCallRequest(id="c1", name="alpha", arguments={"value": 1}),
        ToolCallRequest(id="c2", name="alpha", arguments={"value": 2}),
    ]
    context = _context({"alpha": 5}, total_max_calls=1)
    results = asyncio.run(
        ToolExecutor().execute_batch(
            calls=calls,
            tools=tools,
            context=context,
            task_id=None,
            conversation_id=None,
        )
    )

    assert results[0].ok is True
    assert results[1].ok is False
    assert results[1].error_type == "limit"
    assert context.total_calls == 1


def test_tool_retry_recovers_from_transient_failure() -> None:
    attempts = {"count": 0}

    async def handler(arguments: dict[str, Any]) -> dict[str, Any]:
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise RuntimeError("临时故障")
        return {"attempt": attempts["count"]}

    tools = {"flaky": _make_tool("flaky", handler=handler, max_retries=1)}
    results = asyncio.run(
        ToolExecutor().execute_batch(
            calls=[ToolCallRequest(id="c1", name="flaky", arguments={})],
            tools=tools,
            context=_context({"flaky": 3}),
            task_id=None,
            conversation_id=None,
        )
    )

    assert results[0].ok is True
    assert results[0].result == {"attempt": 2}
    assert attempts["count"] == 2


def test_executor_honors_handler_tool_result_failure() -> None:
    async def handler(arguments: dict[str, Any]) -> ToolResult:
        return ToolResult(
            ok=False,
            result={"status": "error", "output": "before", "stderr": ""},
            error="ValueError: boom",
            error_type="execution",
        )

    tools = {"sandboxish": _make_tool("sandboxish", handler=handler)}
    results = asyncio.run(
        ToolExecutor().execute_batch(
            calls=[ToolCallRequest(id="c1", name="sandboxish", arguments={})],
            tools=tools,
            context=_context({"sandboxish": 2}),
            task_id=None,
            conversation_id=None,
        )
    )

    assert results[0].ok is False
    assert results[0].error_type == "execution"
    assert results[0].result["status"] == "error"


def test_plan_model_call_shrinks_and_rejects_when_budget_exhausted() -> None:
    roomy = plan_model_call(
        spent_tokens=9000,
        prompt_tokens=1000,
        requested_tokens=800,
        budget=12000,
    )
    assert roomy.allowed is True
    assert roomy.max_tokens == 800

    tight = plan_model_call(
        spent_tokens=10500,
        prompt_tokens=800,
        requested_tokens=800,
        budget=12000,
    )
    assert tight.allowed is True
    assert tight.max_tokens == 500

    exhausted = plan_model_call(
        spent_tokens=11900,
        prompt_tokens=500,
        requested_tokens=800,
        budget=12000,
    )
    assert exhausted.allowed is False
    assert exhausted.max_tokens == 0


def test_deepseek_declares_native_tool_calling() -> None:
    from app.model.deepseek import DeepSeekProvider

    assert DeepSeekProvider.supports_native_tools is True
