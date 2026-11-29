"""Skill Executor：让 Skill 真实驱动 Tool，而不是只注入一段 Prompt。

状态语义（避免把加载当成成功）：
- methodology_ready：已加载方法论，尚无工具证据，也未提交结果；
- tools_completed：声明的工具全部真实执行成功，仍等待结构化结果校验；
- tools_failed：工具执行失败或缺少必需工具；
- input_invalid / permission_denied：未进入执行。
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from app.agents.config import AgentProfile
from app.skills.loader import LoadedSkill, skill_loader
from app.skills.registry import (
    SkillDisabledError,
    SkillInputError,
    SkillNotFoundError,
    SkillPermissionError,
    skills_registry,
)

ToolRunner = Callable[[str, dict[str, Any]], Awaitable[Any]]


@dataclass(slots=True)
class ToolEvidence:
    tool: str
    ok: bool
    result: Any = None
    error: str | None = None
    call_id: str = ""

    def to_payload(self) -> dict[str, Any]:
        return {
            "tool": self.tool,
            "ok": self.ok,
            "result": self.result,
            "error": self.error,
            "call_id": self.call_id,
        }


@dataclass(slots=True)
class SkillRun:
    skill: str
    status: str
    loaded: LoadedSkill | None = None
    inputs: dict[str, Any] = field(default_factory=dict)
    evidence: list[ToolEvidence] = field(default_factory=list)
    executed_tools: list[str] = field(default_factory=list)
    missing_tools: list[str] = field(default_factory=list)
    error: str | None = None
    error_type: str | None = None

    @property
    def tools_ok(self) -> bool:
        return bool(self.evidence) and all(item.ok for item in self.evidence)

    def to_payload(self) -> dict[str, Any]:
        payload = self.loaded.to_payload() if self.loaded else {"skill": self.skill}
        payload.update(
            {
                "skill": self.skill,
                "status": self.status,
                "executed_tools": self.executed_tools,
                "missing_tools": self.missing_tools,
                "tool_evidence": [item.to_payload() for item in self.evidence],
                "error": self.error,
                "error_type": self.error_type,
            }
        )
        return payload


class SkillExecutor:
    async def execute(
        self,
        profile: AgentProfile,
        skill_name: str,
        inputs: dict[str, Any] | None = None,
        *,
        run_tool: ToolRunner | None = None,
        tool_plan: list[dict[str, Any]] | None = None,
    ) -> SkillRun:
        payload = inputs or {}
        try:
            loaded = skill_loader.load(profile, skill_name)
            payload = skills_registry.validate_inputs(profile, skill_name, payload)
        except SkillPermissionError as exc:
            return SkillRun(
                skill=skill_name,
                status="permission_denied",
                inputs=payload,
                error=str(exc),
                error_type="permission",
            )
        except SkillDisabledError as exc:
            return SkillRun(
                skill=skill_name,
                status="permission_denied",
                inputs=payload,
                error=str(exc),
                error_type="disabled",
            )
        except SkillNotFoundError as exc:
            return SkillRun(
                skill=skill_name,
                status="input_invalid",
                inputs=payload,
                error=f"Skill 不存在：{exc}",
                error_type="not_found",
            )
        except (SkillInputError, RuntimeError) as exc:
            return SkillRun(
                skill=skill_name,
                status="input_invalid",
                inputs=payload,
                error=str(exc),
                error_type="validation",
            )

        plan = tool_plan or []
        if not plan:
            return SkillRun(
                skill=skill_name,
                status="methodology_ready",
                loaded=loaded,
                inputs=payload,
            )

        if run_tool is None:
            return SkillRun(
                skill=skill_name,
                status="tools_failed",
                loaded=loaded,
                inputs=payload,
                error="提供了 tool_plan，但没有可用的工具执行器",
                error_type="execution",
            )

        declared = set(loaded.required_tools)
        unexpected = [
            step.get("tool", "") for step in plan if declared and step.get("tool") not in declared
        ]
        if unexpected:
            return SkillRun(
                skill=skill_name,
                status="tools_failed",
                loaded=loaded,
                inputs=payload,
                error=(
                    "Skill 未声明的工具被拒绝执行："
                    + "、".join(str(item) for item in unexpected)
                ),
                error_type="permission",
            )

        evidence: list[ToolEvidence] = []
        executed: list[str] = []
        for index, step in enumerate(plan):
            tool_name = str(step.get("tool", ""))
            arguments = step.get("arguments") or {}
            if not isinstance(arguments, dict):
                evidence.append(
                    ToolEvidence(
                        tool=tool_name,
                        ok=False,
                        error="工具参数必须是对象",
                        call_id=str(step.get("call_id", f"{skill_name}-{index}")),
                    )
                )
                continue
            try:
                result = await run_tool(tool_name, arguments)
            except Exception as exc:  # noqa: BLE001 - 工具异常必须如实记录
                evidence.append(
                    ToolEvidence(
                        tool=tool_name,
                        ok=False,
                        error=f"{type(exc).__name__}: {exc}",
                        call_id=str(step.get("call_id", f"{skill_name}-{index}")),
                    )
                )
                continue
            ok = bool(getattr(result, "ok", False))
            evidence.append(
                ToolEvidence(
                    tool=tool_name,
                    ok=ok,
                    result=getattr(result, "result", None),
                    error=getattr(result, "error", None),
                    call_id=str(step.get("call_id", f"{skill_name}-{index}")),
                )
            )
            if ok:
                executed.append(tool_name)

        missing_tools = [name for name in loaded.required_tools if name not in executed]
        failed = [item for item in evidence if not item.ok]
        status = "tools_failed" if failed or missing_tools else "tools_completed"
        return SkillRun(
            skill=skill_name,
            status=status,
            loaded=loaded,
            inputs=payload,
            evidence=evidence,
            executed_tools=executed,
            missing_tools=missing_tools,
            error=(
                "工具执行失败：" + "；".join(item.error or item.tool for item in failed)
                if failed
                else (
                    "缺少必需工具证据：" + "、".join(missing_tools)
                    if missing_tools
                    else None
                )
            ),
            error_type="execution" if failed or missing_tools else None,
        )


skill_executor = SkillExecutor()
