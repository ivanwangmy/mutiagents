"""Agent 工具运行时上下文。

工具 handler 的签名是 `(arguments) -> result`，本身不接收当前对话/用户信息。
为了让 Mia 的专业知识检索工具能按「当前登录用户」做权限过滤，工具执行器在
调用 handler 前把对话标识写入这个 contextvar，工具再据此解析出真实 User。

contextvar 在同一个 asyncio 任务内可见；execute_batch 内的并行分支共享同一
批 ToolContext（conversation_id 一致），因此不会出现串号。
"""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass


@dataclass(slots=True)
class AgentToolRuntime:
    conversation_id: str | None = None
    task_id: str | None = None
    agent_id: str | None = None


agent_tool_runtime: ContextVar[AgentToolRuntime | None] = ContextVar(
    "agent_tool_runtime", default=None
)

__all__ = ["AgentToolRuntime", "agent_tool_runtime"]
