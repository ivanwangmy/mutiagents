from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

# 工具分类与安全等级使用固定枚举，注册时强校验，避免出现“未分类/未知等级”的工具
TOOL_CATEGORIES = {
    "math",
    "data",
    "datetime",
    "text",
    "web",
    "file",
    "skill",
    "general",
}
RISK_LEVELS = {"low", "medium", "high"}
SECURITY_LEVELS = {"safe", "restricted", "isolated"}
_TOOL_NAME = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_VERSION = re.compile(r"^\d+\.\d+\.\d+$")


@dataclass(slots=True)
class ToolResult:
    ok: bool
    result: Any = None
    error: str | None = None
    duration_ms: int = 0
    truncated: bool = False
    error_type: str | None = None

    def to_payload(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "result": self.result,
            "error": self.error,
            "error_type": self.error_type,
            "duration_ms": self.duration_ms,
            "truncated": self.truncated,
        }


@dataclass(slots=True)
class ToolContext:
    agent_id: str
    task_id: str
    conversation_id: str
    call_counts: dict[str, int] = field(default_factory=dict)
    # 仅记录真实执行成功的工具，供 Skill 结果校验核对工具证据
    success_counts: dict[str, int] = field(default_factory=dict)
    max_calls: dict[str, int] = field(default_factory=dict)
    total_max_calls: int = 0
    total_calls: int = 0

    def can_call(self, tool_name: str) -> tuple[bool, str | None]:
        limit = self.max_calls.get(tool_name)
        if limit is None:
            return False, f"Agent 未被授权使用工具 {tool_name}"
        if self.total_max_calls and self.total_calls >= self.total_max_calls:
            return False, f"本任务工具调用总数已达上限（{self.total_max_calls} 次）"
        used = self.call_counts.get(tool_name, 0)
        if used >= limit:
            return False, f"工具 {tool_name} 本任务调用次数已达上限（{limit} 次）"
        return True, None

    def record(self, tool_name: str, ok: bool = True) -> None:
        self.call_counts[tool_name] = self.call_counts.get(tool_name, 0) + 1
        if ok:
            self.success_counts[tool_name] = self.success_counts.get(tool_name, 0) + 1
        self.total_calls += 1

    def has_total_headroom(self, count: int = 1) -> bool:
        if not self.total_max_calls:
            return True
        return self.total_calls + count <= self.total_max_calls


ToolHandler = Callable[[dict[str, Any]], Awaitable[Any]]


@dataclass(slots=True)
class ToolDefinition:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: ToolHandler
    timeout_seconds: float = 10.0
    risk_level: str = "low"
    requires_isolation: bool = False
    category: str = "general"
    error_policy: str = "失败时把真实错误返回模型，由模型决定重试或改用其他方案"
    # 纯函数、无共享状态且无顺序依赖的工具可安全并行执行
    parallel_safe: bool = True
    # 瞬时错误（超时/执行异常）最大重试次数；默认不重试
    max_retries: int = 0
    version: str = "1.0.0"
    # 安全等级：safe=纯计算；restricted=只读外部数据；isolated=必须隔离执行
    security_level: str = "safe"
    # 权限模型：agent_profile 表示必须在 persona.tool_permissions 中显式授权
    permission: str = "agent_profile"
    tags: list[str] = field(default_factory=list)

    def validate(self) -> None:
        """注册前校验工具元数据与参数契约，失败直接抛 ValueError。"""
        if not _TOOL_NAME.match(self.name):
            raise ValueError(
                f"工具名称不合法：{self.name}（须为小写字母开头，仅含小写字母、数字、下划线）"
            )
        if not self.description.strip():
            raise ValueError(f"工具 {self.name} 缺少 description")
        if len(self.description) > 1024:
            raise ValueError(f"工具 {self.name} 的 description 超过 1024 字符")
        if not isinstance(self.parameters, dict) or self.parameters.get("type") != "object":
            raise ValueError(f"工具 {self.name} 的 parameters 必须是 type=object 的 JSON Schema")
        if not isinstance(self.parameters.get("properties"), dict):
            raise ValueError(f"工具 {self.name} 的 parameters.properties 必须是对象")
        if not callable(self.handler):
            raise ValueError(f"工具 {self.name} 的 handler 不可调用")
        if not (0 < self.timeout_seconds <= 300):
            raise ValueError(f"工具 {self.name} 的 timeout_seconds 必须在 (0, 300] 内")
        if self.category not in TOOL_CATEGORIES:
            raise ValueError(
                f"工具 {self.name} 的分类 {self.category} 未登记，可选：{sorted(TOOL_CATEGORIES)}"
            )
        if self.risk_level not in RISK_LEVELS:
            raise ValueError(f"工具 {self.name} 的风险等级 {self.risk_level} 不合法")
        if self.security_level not in SECURITY_LEVELS:
            raise ValueError(f"工具 {self.name} 的安全等级 {self.security_level} 不合法")
        if self.requires_isolation and self.security_level != "isolated":
            raise ValueError(
                f"工具 {self.name} 声明 requires_isolation，安全等级必须为 isolated"
            )
        if not _VERSION.match(self.version):
            raise ValueError(f"工具 {self.name} 的版本号必须形如 1.0.0，收到：{self.version}")
        if not self.permission.strip():
            raise ValueError(f"工具 {self.name} 缺少 permission 声明")
        if not isinstance(self.tags, list) or not all(isinstance(tag, str) for tag in self.tags):
            raise ValueError(f"工具 {self.name} 的 tags 必须是字符串列表")

    def summary(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "category": self.category,
            "version": self.version,
            "timeout_seconds": self.timeout_seconds,
            "risk_level": self.risk_level,
            "security_level": self.security_level,
            "permission": self.permission,
            "requires_isolation": self.requires_isolation,
            "parallel_safe": self.parallel_safe,
            "max_retries": self.max_retries,
            "tags": list(self.tags),
            "error_policy": self.error_policy,
            "parameters": self.parameters,
        }

    def to_openai_tool(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }
