from __future__ import annotations

import json
from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.agents.config import AgentProfile
from app.agents.state import AgentState
from app.core.budget import plan_model_call
from app.core.config import settings
from app.core.logging import get_logger
from app.events import event_broker
from app.memory.runtime import memory_runtime
from app.model.base import ModelError, ToolCallRequest
from app.model.dsml import detect_tool_protocol_leak, repair_dsml_calls
from app.model.registry import model_registry
from app.tools.base import ToolContext
from app.tools.executor import tool_executor
from app.tools.permissions import tool_permission_manager
from app.utils.tokens import estimate_messages_tokens

logger = get_logger(__name__)

# 文件类任务常有 5 个以上步骤，工具轮次要能覆盖完整流程；
# 真正的成本约束由 task_token_budget 与 TASK_MAX_MODEL_CALLS 控制。
MAX_TOOL_ROUNDS = 6
MAX_TOOL_MESSAGE_CHARS = 2000
# 重复工具结果的短提示：避免同一证据在多轮里反复回填挤占 token 预算。
_DUPLICATE_TOOL_MESSAGE = (
    '{"status":"duplicate",'
    '"message":"该工具已用相同参数调用过，结果见上文，请勿重复调用，请直接基于已有结果作答。"}'
)


def _call_signature(name: str, arguments: dict[str, Any]) -> str:
    return name + ":" + json.dumps(arguments or {}, sort_keys=True, ensure_ascii=False, default=str)


def _compact_tool_digest(messages: list[dict[str, Any]]) -> str:
    """把已回填的工具结果压缩成短摘要，供预算耗尽时收尾生成使用。"""
    parts: list[str] = []
    for msg in messages:
        if msg.get("role") != "tool":
            continue
        content = str(msg.get("content") or "")
        if not content or "duplicate" in content[:80]:
            continue
        parts.append(content[:900])
        if len(parts) >= 4:
            break
    return "\n---\n".join(parts)


def _seen_call_signatures(messages: list[dict[str, Any]]) -> set[str]:
    """从已回填工具结果的 assistant tool_calls 中提取本任务已执行过的签名。

    只统计已有对应 tool 结果消息的调用。generate 阶段会把本轮刚生成的
    assistant tool_calls 先追加进 chat_messages 再交给 run_tools 执行，
    这些调用尚无结果，不能计入 seen，否则首轮调用会被全部误判为重复。
    """
    executed_ids: set[str] = {
        msg["tool_call_id"]
        for msg in messages
        if msg.get("role") == "tool" and msg.get("tool_call_id")
    }
    seen: set[str] = set()
    for msg in messages:
        if msg.get("role") != "assistant":
            continue
        for tc in msg.get("tool_calls") or []:
            if tc.get("id") not in executed_ids:
                continue
            fn = tc.get("function") or {}
            name = fn.get("name") or ""
            raw_args = fn.get("arguments") or "{}"
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
            except (json.JSONDecodeError, TypeError):
                args = {}
            seen.add(_call_signature(name, args))
    return seen


class AgentGraphFactory:
    """把单个 Agent 的一次执行构建为 LangGraph 状态图。

    第 4 轮：单次生成。
    第 5 轮：generate ↔ tools 真实 Tool Calling 循环，最多 MAX_TOOL_ROUNDS 轮。
    """

    def __init__(self) -> None:
        self._cache: dict[str, CompiledStateGraph] = {}

    def create(self, profile: AgentProfile) -> CompiledStateGraph:
        cached = self._cache.get(profile.id)
        if cached is not None:
            return cached

        max_tokens = min(profile.runtime.max_output_tokens, settings.max_output_tokens)
        tools = tool_permission_manager.tools_for(profile)
        tool_schemas = [tool.to_openai_tool() for tool in tools.values()]
        max_calls = tool_permission_manager.max_calls_for(profile)

        async def generate(state: AgentState) -> dict[str, Any]:
            provider = model_registry.get(
                model=profile.runtime.model,
                temperature=profile.runtime.temperature,
                max_tokens=max_tokens,
            )
            usage_before = state.get("usage") or {}
            spent = usage_before.get("prompt_tokens", 0) + usage_before.get(
                "completion_tokens", 0
            )
            plan = plan_model_call(
                spent_tokens=spent,
                prompt_tokens=estimate_messages_tokens(state["chat_messages"]),
                requested_tokens=max_tokens,
                budget=settings.task_token_budget,
            )
            if not plan.allowed:
                # P1 可靠性修复：预算耗尽时不再直接以空回答失败。若上文已有真实工具
                # 证据，用"最小化上下文 + 证据摘要 + 禁用工具"做一次收尾生成，保证
                # 用户拿到基于证据的回答；仅当连收尾都无法进行时才报错。
                tool_digest = _compact_tool_digest(state["chat_messages"])
                if tool_digest:
                    fallback_messages = [
                        {"role": "system", "content": state["chat_messages"][0]["content"]},
                        {"role": "user", "content": (
                            "请仅根据下面已取得的真实工具结果，直接给出最终回答，"
                            "不要再调用任何工具，不要编造未取得的证据；若证据不足就如实说明。\n\n"
                            "【已取得的证据摘要】\n" + tool_digest + "\n\n"
                            "【用户问题】\n" + (state.get("question") or "")
                        )},
                    ]
                    try:
                        fallback = await provider.complete(
                            fallback_messages, tools=None, tool_choice=None,
                            max_tokens=min(max_tokens, 900), temperature=profile.runtime.temperature,
                        )
                        fb_text = (fallback.content or "").strip()
                        if fb_text and not detect_tool_protocol_leak(fb_text):
                            logger.warning("token 预算耗尽，已用证据摘要收尾作答：agent=%s", profile.id)
                            return {
                                "content": fb_text,
                                "finish_reason": "budget_wrap_up",
                                "tool_calls": [],
                                "usage": {
                                    "prompt_tokens": spent + fallback.usage.prompt_tokens,
                                    "completion_tokens": usage_before.get("completion_tokens", 0)
                                    + fallback.usage.completion_tokens,
                                    "reasoning_tokens": fallback.usage.reasoning_tokens,
                                },
                                "model": fallback.model,
                                "iterations": state.get("iterations", 0) + 1,
                                "chat_messages": list(state["chat_messages"]),
                            }
                    except ModelError:
                        pass
                raise ModelError(
                    f"任务 token 预算不足，无法继续生成：{plan.reason}", kind="token_budget"
                )
            allow_tools = (
                bool(tool_schemas)
                and state.get("tool_rounds", 0) < MAX_TOOL_ROUNDS
            )
            response = await provider.complete(
                state["chat_messages"],
                tools=tool_schemas if allow_tools else None,
                tool_choice="auto" if allow_tools else None,
                max_tokens=plan.max_tokens,
                temperature=profile.runtime.temperature,
            )
            calls = [
                {"id": call.id, "name": call.name, "arguments": call.arguments}
                for call in response.tool_calls
            ]
            content = response.content
            if not calls and detect_tool_protocol_leak(content):
                # 模型把工具调用写进了正文：尝试用显式兼容适配器解析并真实执行，
                # 解析失败时拒绝把该文本当作最终回答。
                content, repaired = repair_dsml_calls(content, set(tools))
                if repaired:
                    logger.warning(
                        "DSML 兼容适配器解析到非原生工具调用：agent=%s tools=%s",
                        profile.id,
                        [call.name for call in repaired],
                    )
                    calls = [
                        {
                            "id": call.id,
                            "name": call.name,
                            "arguments": call.arguments,
                            "protocol": call.protocol,
                        }
                        for call in repaired
                    ]
                else:
                    raise ModelError(
                        "模型输出了未解析的工具调用标记，工具未执行，"
                        "已拒绝把该文本当作最终回答"
                    )
            if not calls and not (content or "").strip():
                # 工具轮次耗尽或模型偶发空响应时，不能直接把“空内容”当失败：
                # 上文已有真实工具结果，强制一次不带工具的重试，让模型基于证据作答。
                nudge = list(state["chat_messages"]) + [
                    {
                        "role": "user",
                        "content": (
                            "请直接基于上文已经获得的工具结果给出最终回答，"
                            "不要再调用工具，也不要重复已完成的检索步骤。"
                        ),
                    }
                ]
                retry = await provider.complete(
                    nudge,
                    tools=None,
                    tool_choice=None,
                    max_tokens=plan.max_tokens,
                    temperature=profile.runtime.temperature,
                )
                retry_text = (retry.content or "").strip()
                if retry_text and detect_tool_protocol_leak(retry_text):
                    raise ModelError(
                        "最终回答仍包含工具调用标记，工具未执行，"
                        "已拒绝把该文本当作最终回答"
                    )
                if retry_text:
                    logger.warning(
                        "模型首次返回空内容，已基于工具证据重试作答：agent=%s", profile.id
                    )
                    content = retry.content
                return {
                    "content": content,
                    "finish_reason": (
                        retry.finish_reason if retry_text else response.finish_reason
                    ),
                    "tool_calls": [],
                    "usage": {
                        "prompt_tokens": usage_before.get("prompt_tokens", 0)
                        + response.usage.prompt_tokens
                        + retry.usage.prompt_tokens,
                        "completion_tokens": usage_before.get("completion_tokens", 0)
                        + response.usage.completion_tokens
                        + retry.usage.completion_tokens,
                        "reasoning_tokens": usage_before.get("reasoning_tokens", 0)
                        + response.usage.reasoning_tokens
                        + retry.usage.reasoning_tokens,
                    },
                    "model": retry.model if retry_text else response.model,
                    "iterations": state.get("iterations", 0) + 1,
                    "chat_messages": list(state["chat_messages"]),
                }
            if calls:
                messages = list(state["chat_messages"])
                messages.append(
                    {
                        "role": "assistant",
                        "content": content or "",
                        "tool_calls": [
                            {
                                "id": call["id"],
                                "type": "function",
                                "function": {
                                    "name": call["name"],
                                    "arguments": json.dumps(
                                        call["arguments"], ensure_ascii=False
                                    ),
                                },
                            }
                            for call in calls
                        ],
                    }
                )
            else:
                messages = list(state["chat_messages"])
            return {
                "content": content,
                "finish_reason": response.finish_reason,
                "tool_calls": calls,
                "usage": {
                    "prompt_tokens": usage_before.get("prompt_tokens", 0)
                    + response.usage.prompt_tokens,
                    "completion_tokens": usage_before.get("completion_tokens", 0)
                    + response.usage.completion_tokens,
                    "reasoning_tokens": usage_before.get("reasoning_tokens", 0)
                    + response.usage.reasoning_tokens,
                },
                "model": response.model,
                "iterations": state.get("iterations", 0) + 1,
                "chat_messages": messages,
            }

        async def run_tools(state: AgentState) -> dict[str, Any]:
            conversation_id = state.get("conversation_id") or ""
            task_id = state.get("task_id") or None
            context = ToolContext(
                agent_id=profile.id,
                task_id=state.get("task_id", ""),
                conversation_id=conversation_id,
                call_counts=dict(state.get("tool_call_counts") or {}),
                success_counts=dict(state.get("tool_success_counts") or {}),
                max_calls=max_calls,
                total_max_calls=settings.task_max_tool_calls,
            )
            messages = list(state["chat_messages"])
            logs = list(state.get("tool_log") or [])
            calls = list(state.get("tool_calls") or [])
            # 用带上下文的工具集重建，use_skill 才能拿到本任务真实工具证据
            tools = tool_permission_manager.tools_for(profile, context)

            # 开始事件先发出，再批量执行；独立工具并行，同名/非并行安全工具串行
            for call in calls:
                if not conversation_id:
                    continue
                await event_broker.emit(
                    "agent_tool_call",
                    conversation_id=conversation_id,
                    task_id=task_id,
                    agent_id=profile.id,
                    payload={
                        "call_id": call["id"],
                        "tool": call["name"],
                        "arguments": call.get("arguments") or {},
                        "mode": call.get("protocol", "native"),
                    },
                )
                await event_broker.emit(
                    "tool_started",
                    conversation_id=conversation_id,
                    task_id=task_id,
                    agent_id=profile.id,
                    payload={
                        "call_id": call["id"],
                        "tool": call["name"],
                        "arguments": call.get("arguments") or {},
                    },
                )
                if call["name"] == "use_skill":
                    await event_broker.emit(
                        "skill_selected",
                        conversation_id=conversation_id,
                        task_id=task_id,
                        agent_id=profile.id,
                        payload={
                            "call_id": call["id"],
                            "skill": (call.get("arguments") or {}).get("skill"),
                            "inputs": (call.get("arguments") or {}).get("input"),
                        },
                    )

            # P1 可靠性修复：同一任务内对相同工具+相同参数的重复调用不再真实执行，
            # 以短提示回填，防止学情工具被反复调用耗尽 token 预算（实测 9/20 问无回答）。
            seen = _seen_call_signatures(messages)
            fresh_calls: list[dict[str, Any]] = []
            duplicate_ids: set[str] = set()
            for call in calls:
                sig = _call_signature(call["name"], call.get("arguments") or {})
                if sig in seen:
                    duplicate_ids.add(call["id"])
                else:
                    seen.add(sig)
                    fresh_calls.append(call)

            requests = [
                ToolCallRequest(
                    id=call["id"],
                    name=call["name"],
                    arguments=call.get("arguments") or {},
                )
                for call in fresh_calls
            ]
            results = await tool_executor.execute_batch(
                calls=requests,
                tools=tools,
                context=context,
                task_id=task_id,
                conversation_id=conversation_id or None,
            ) if requests else []

            fresh_by_id = {call["id"]: (call, result) for call, result in zip(fresh_calls, results)}
            for call in calls:
                call_id = call["id"]
                if call_id in duplicate_ids:
                    logs.append({"tool": call["name"], "ok": True, "error": None,
                                 "duration_ms": 0, "duplicate": True})
                    messages.append({
                        "role": "tool",
                        "tool_call_id": call_id,
                        "content": _DUPLICATE_TOOL_MESSAGE,
                    })
                    continue
                pair = fresh_by_id.get(call_id)
                if pair is None:
                    continue
                result = pair[1]
                if call["name"] == "use_skill" and conversation_id:
                    skill_payload = result.result if isinstance(result.result, dict) else {}
                    evaluation = skill_payload.get("evaluation") or {}
                    skill_name = skill_payload.get("skill") or (
                        call.get("arguments") or {}
                    ).get("skill")
                    await event_broker.emit(
                        "skill_loaded" if result.ok else "skill_failed",
                        conversation_id=conversation_id,
                        task_id=task_id,
                        agent_id=profile.id,
                        payload={
                            "call_id": call["id"],
                            "skill": skill_name,
                            "status": skill_payload.get("status"),
                            "steps": skill_payload.get("steps") or [],
                            "required_inputs": skill_payload.get("required_inputs") or [],
                            "required_tools": skill_payload.get("required_tools") or [],
                            "error": result.error,
                        },
                    )
                    if evaluation:
                        await event_broker.emit(
                            "skill_evaluated",
                            conversation_id=conversation_id,
                            task_id=task_id,
                            agent_id=profile.id,
                            payload={
                                "call_id": call["id"],
                                "skill": skill_name,
                                "status": evaluation.get("status"),
                                "issues": evaluation.get("issues") or [],
                            },
                        )
                    if result.ok and evaluation.get("status") == "passed":
                        await event_broker.emit(
                            "skill_completed",
                            conversation_id=conversation_id,
                            task_id=task_id,
                            agent_id=profile.id,
                            payload={"call_id": call["id"], "skill": skill_name},
                        )
                if conversation_id:
                    await event_broker.emit(
                        "tool_completed" if result.ok else "tool_failed",
                        conversation_id=conversation_id,
                        task_id=task_id,
                        agent_id=profile.id,
                        payload={
                            "call_id": call["id"],
                            "tool": call["name"],
                            "ok": result.ok,
                            "duration_ms": result.duration_ms,
                            "error": result.error,
                            "result": json.dumps(
                                result.to_payload(), ensure_ascii=False
                            )[:500],
                        },
                    )
                logs.append(
                    {
                        "tool": call["name"],
                        "ok": result.ok,
                        "error": result.error,
                        "duration_ms": result.duration_ms,
                    }
                )
                content = json.dumps(result.to_payload(), ensure_ascii=False)
                if len(content) > MAX_TOOL_MESSAGE_CHARS:
                    content = content[:MAX_TOOL_MESSAGE_CHARS] + "…(结果已截断)"
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call["id"],
                        "content": content,
                    }
                )
            return {
                "chat_messages": messages,
                "tool_calls": [],
                "tool_call_counts": context.call_counts,
                "tool_success_counts": context.success_counts,
                "tool_rounds": state.get("tool_rounds", 0) + 1,
                "tool_log": logs,
            }

        def route_after_generate(state: AgentState) -> str:
            if state.get("tool_calls") and state.get("tool_rounds", 0) < MAX_TOOL_ROUNDS:
                return "tools"
            return "end"

        graph = StateGraph(AgentState)
        graph.add_node("generate", generate)
        graph.add_node("tools", run_tools)
        graph.add_edge(START, "generate")
        graph.add_conditional_edges(
            "generate", route_after_generate, {"tools": "tools", "end": END}
        )
        graph.add_edge("tools", "generate")
        compiled = graph.compile(checkpointer=memory_runtime.checkpointer)
        self._cache[profile.id] = compiled
        return compiled


agent_graph_factory = AgentGraphFactory()


def ensure_content(state: AgentState) -> str:
    content = (state.get("content") or "").strip()
    if not content:
        if state.get("finish_reason") == "length":
            raise ModelError("模型输出达到长度上限但内容为空，请重试", kind="empty_response")
        raise ModelError("模型返回空内容", kind="empty_response")
    return content
