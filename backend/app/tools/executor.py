from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from jsonschema import SchemaError, ValidationError, validate

from app.core.agent_context import AgentToolRuntime, agent_tool_runtime
from app.core.config import settings
from app.core.logging import get_logger
from app.core.knowledge_trace import KNOWLEDGE_TOOLS, diagnostic_arguments, record_retrieval
from app.db.session import SessionLocal
from app.events.broker import event_broker
from app.model.base import ToolCallRequest
from app.models import ToolCall
from app.tools.base import ToolContext, ToolDefinition, ToolResult

logger = get_logger(__name__)

MAX_RESULT_CHARS = 4000


def _json_safe(payload: Any) -> Any:
    return json.loads(json.dumps(payload, ensure_ascii=False, default=str))


def _compact(value: Any, limit: int) -> Any:
    """在不破坏 JSON 结构的前提下压缩过大的工具结果。

    审计日志必须是可解析的 JSON：直接对 dict 做 str() 截断会得到 Python repr，
    下游无法解析，也无法保留 count、by_source 等关键证据字段。
    """
    encoded = json.dumps(value, ensure_ascii=False, default=str)
    if len(encoded) <= limit:
        return value
    if isinstance(value, dict):
        compact: dict[str, Any] = {}
        for key, item in value.items():
            if isinstance(item, (bool, int, float)) or item is None:
                compact[key] = item
            elif isinstance(item, str):
                compact[key] = item[:300]
            elif isinstance(item, list):
                compact[key] = [_compact(entry, 400) for entry in item[:3]]
            elif isinstance(item, dict):
                compact[key] = _compact(item, 800)
            else:
                compact[key] = str(item)[:300]
        compact["truncated"] = True
        return compact
    if isinstance(value, list):
        return [_compact(entry, 400) for entry in value[:3]]
    return str(value)[:limit]


class ToolExecutor:
    """真实执行工具：权限 → 参数校验 → 超时执行 → 写入 ToolExecutionLog。"""

    async def execute(
        self,
        *,
        name: str,
        arguments: dict[str, Any],
        tool: ToolDefinition | None,
        context: ToolContext,
        task_id: str | None,
        conversation_id: str | None,
        call_id: str | None = None,
    ) -> ToolResult:
        started = time.perf_counter()
        call_id = call_id or f"{name}-{int(started * 1000)}"

        if tool is None:
            return await self._finish(
                name=name,
                arguments=arguments,
                context=context,
                task_id=task_id,
                conversation_id=conversation_id,
                result=ToolResult(
                    ok=False,
                    error=f"工具未注册或未授权给当前 Agent：{name}",
                    error_type="permission",
                ),
                started=started,
                call_id=call_id,
            )

        allowed, reason = context.can_call(name)
        if not allowed:
            return await self._finish(
                name=name,
                arguments=arguments,
                context=context,
                task_id=task_id,
                conversation_id=conversation_id,
                result=ToolResult(
                    ok=False, error=reason or "工具调用不被允许", error_type="limit"
                ),
                started=started,
                call_id=call_id,
            )

        try:
            validate(instance=arguments, schema=tool.parameters)
        except (ValidationError, SchemaError) as exc:
            message = getattr(exc, "message", str(exc))
            return await self._finish(
                name=name,
                arguments=arguments,
                context=context,
                task_id=task_id,
                conversation_id=conversation_id,
                result=ToolResult(
                    ok=False, error=f"参数校验失败：{message}", error_type="validation"
                ),
                started=started,
                call_id=call_id,
            )

        await self._emit(
            "tool_call_started",
            context=context,
            task_id=task_id,
            conversation_id=conversation_id,
            payload={
                "call_id": call_id,
                "tool": name,
                "category": tool.category,
                "arguments": _json_safe(arguments),
            },
        )

        try:
            attempts = max(0, tool.max_retries) + 1
            result: ToolResult | None = None
            for attempt in range(attempts):
                try:
                    runtime_token = agent_tool_runtime.set(
                        AgentToolRuntime(
                            conversation_id=conversation_id,
                            task_id=task_id,
                            agent_id=context.agent_id,
                        )
                    )
                    try:
                        value = await asyncio.wait_for(
                            tool.handler(arguments), timeout=tool.timeout_seconds
                        )
                    finally:
                        agent_tool_runtime.reset(runtime_token)
                    # handler 可以直接返回 ToolResult 表达结构化失败（如沙箱运行错误），
                    # 避免把「执行失败但拿到了 stdout/stderr」伪装成成功。
                    if isinstance(value, ToolResult):
                        result = value
                    else:
                        result = ToolResult(ok=True, result=value)
                    context.record(name)
                    break
                except TimeoutError:
                    result = ToolResult(
                        ok=False,
                        error=f"工具执行超时（>{tool.timeout_seconds} 秒）",
                        error_type="timeout",
                    )
                    context.record(name, ok=False)
                except ValueError as exc:
                    # 参数/契约错误属于可重试错误，不消耗调用配额
                    logger.info("工具参数错误：%s error=%s", name, type(exc).__name__ if name in KNOWLEDGE_TOOLS else exc)
                    result = ToolResult(
                        ok=False,
                        error=f"{type(exc).__name__}: {exc}",
                        error_type="validation",
                    )
                    break
                except Exception as exc:  # noqa: BLE001 - 工具失败必须回传模型
                    logger.warning("工具执行失败：%s error=%s", name, type(exc).__name__ if name in KNOWLEDGE_TOOLS else exc)
                    result = ToolResult(
                        ok=False,
                        error=f"{type(exc).__name__}: {exc}",
                        error_type="execution",
                    )
                    context.record(name, ok=False)
                if attempt + 1 < attempts:
                    logger.info(
                        "工具重试：%s attempt=%s/%s", name, attempt + 1, attempts - 1
                    )
                    await asyncio.sleep(settings.tool_retry_delay_seconds)
            assert result is not None
        except Exception as exc:  # noqa: BLE001 - 兜底，确保有结果回传
            result = ToolResult(
                ok=False, error=f"{type(exc).__name__}: {exc}", error_type="execution"
            )

        return await self._finish(
            name=name,
            arguments=arguments,
            context=context,
            task_id=task_id,
            conversation_id=conversation_id,
            result=result,
            started=started,
            call_id=call_id,
        )

    async def execute_batch(
        self,
        *,
        calls: list[ToolCallRequest],
        tools: dict[str, ToolDefinition],
        context: ToolContext,
        task_id: str | None,
        conversation_id: str | None,
    ) -> list[ToolResult]:
        """执行同一轮模型返回的多个工具调用。

        并行规则（保证正确性优先于吞吐）：
        - 只有声明 parallel_safe、且本轮内名称互不相同的工具才会并行；
        - 同名工具串行执行，避免单工具配额竞争；
        - 未注册/未授权/非并行安全的工具按原始顺序串行执行；
        - 返回结果始终与传入 calls 的顺序一致，供按 call_id 回填模型。
        """
        if not calls:
            return []

        results: list[ToolResult | None] = [None] * len(calls)
        parallel_indices: list[int] = []
        seen_names: set[str] = set()
        for index, call in enumerate(calls):
            tool = tools.get(call.name)
            if tool is None or not tool.parallel_safe or call.name in seen_names:
                continue
            if not context.has_total_headroom(len(parallel_indices) + 1):
                continue
            parallel_indices.append(index)
            seen_names.add(call.name)

        if len(parallel_indices) > 1:
            semaphore = asyncio.Semaphore(max(1, settings.tool_max_parallel))

            async def _run(index: int) -> ToolResult:
                call = calls[index]
                async with semaphore:
                    return await self.execute(
                        name=call.name,
                        arguments=call.arguments,
                        tool=tools.get(call.name),
                        context=context,
                        task_id=task_id,
                        conversation_id=conversation_id,
                        call_id=call.id,
                    )

            gathered = await asyncio.gather(
                *(_run(index) for index in parallel_indices), return_exceptions=True
            )
            for index, item in zip(parallel_indices, gathered):
                if isinstance(item, ToolResult):
                    results[index] = item
                else:
                    results[index] = ToolResult(
                        ok=False,
                        error=f"{type(item).__name__}: {item}",
                        error_type="execution",
                    )

        for index, call in enumerate(calls):
            if results[index] is not None:
                continue
            results[index] = await self.execute(
                name=call.name,
                arguments=call.arguments,
                tool=tools.get(call.name),
                context=context,
                task_id=task_id,
                conversation_id=conversation_id,
                call_id=call.id,
            )
        return [item for item in results if item is not None]

    async def _finish(
        self,
        *,
        name: str,
        arguments: dict[str, Any],
        context: ToolContext,
        task_id: str | None,
        conversation_id: str | None,
        result: ToolResult,
        started: float,
        call_id: str,
    ) -> ToolResult:
        result.duration_ms = int((time.perf_counter() - started) * 1000)
        retrieval_trace = record_retrieval(name=name, arguments=arguments, result=result,
            task_id=task_id, call_id=call_id, agent_id=context.agent_id)
        payload = _json_safe(result.to_payload())
        if len(json.dumps(payload, ensure_ascii=False)) > MAX_RESULT_CHARS:
            payload["result"] = _compact(payload.get("result"), MAX_RESULT_CHARS // 2)
            payload["truncated"] = True
        if retrieval_trace is not None:
            # Operational logs carry IDs only. The original ToolResult still goes
            # to the unchanged answer workflow.
            payload = {"ok": result.ok, "retrieval_trace": retrieval_trace,
                       "error_type": retrieval_trace["error_type"], "duration_ms": result.duration_ms}
        try:
            async with SessionLocal() as session:
                session.add(
                    ToolCall(
                        task_id=task_id,
                        conversation_id=conversation_id,
                        agent_id=context.agent_id,
                        tool_name=name,
                        arguments=diagnostic_arguments(arguments) if retrieval_trace is not None else _json_safe(arguments),
                        result=payload,
                        status="success" if result.ok else "error",
                        error="knowledge_tool_failed" if retrieval_trace is not None and result.error else result.error,
                        duration_ms=result.duration_ms,
                    )
                )
                await session.commit()
        except Exception as exc:  # noqa: BLE001 - 日志失败不影响工具结果
            logger.warning("工具执行日志写入失败：%s", type(exc).__name__ if retrieval_trace is not None else exc)

        if retrieval_trace is not None:
            await self._emit("knowledge_retrieval", context=context, task_id=task_id,
                conversation_id=conversation_id, payload={"trace": retrieval_trace})

        await self._emit(
            "tool_call_completed" if result.ok else "tool_call_failed",
            context=context,
            task_id=task_id,
            conversation_id=conversation_id,
            payload={
                "call_id": call_id,
                "tool": name,
                "status": "success" if result.ok else "error",
                "error_type": result.error_type,
                "error": result.error,
                "duration_ms": result.duration_ms,
                "result_preview": str(payload.get("result"))[:500],
            },
        )
        return result

    async def _emit(
        self,
        event_type: str,
        *,
        context: ToolContext,
        task_id: str | None,
        conversation_id: str | None,
        payload: dict[str, Any],
    ) -> None:
        if not conversation_id:
            return
        try:
            await event_broker.emit(
                event_type,
                conversation_id=conversation_id,
                task_id=task_id,
                agent_id=context.agent_id,
                payload=payload,
            )
        except Exception as exc:  # noqa: BLE001 - 事件失败不影响工具执行
            logger.warning("工具事件写入失败：type=%s error=%s", event_type, exc)


tool_executor = ToolExecutor()
