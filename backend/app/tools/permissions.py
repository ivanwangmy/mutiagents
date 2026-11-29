from __future__ import annotations

from typing import Any

from app.agents.config import AgentProfile
from app.core.logging import get_logger
from app.skills.evaluator import skill_evaluator
from app.skills.executor import SkillRun
from app.skills.loader import skill_loader
from app.skills.registry import (
    SkillDisabledError,
    SkillInputError,
    SkillNotFoundError,
    SkillPermissionError,
    skills_registry,
)
from app.tools.base import ToolContext, ToolDefinition
from app.tools.registry import ToolRegistry, tool_registry

logger = get_logger(__name__)

USE_SKILL = "use_skill"


class ToolPermissionManager:
    """按 AgentProfile 构建真实可用的工具集合。

    权限来源只有 persona 中的 tool_permissions，未登记的工具不会下发给模型，
    也不会在 ToolExecutor 中被执行。传入 context 时，use_skill 能读取本任务
    真实执行成功的工具，作为结构化结果校验的证据。
    """

    def __init__(self, registry: ToolRegistry | None = None) -> None:
        self.registry = registry or tool_registry

    def tools_for(
        self, profile: AgentProfile, context: ToolContext | None = None
    ) -> dict[str, ToolDefinition]:
        tools: dict[str, ToolDefinition] = {}
        for permission in profile.tool_permissions:
            if permission.name == USE_SKILL:
                tool = self._build_use_skill_tool(profile, context)
                if tool is not None:
                    tools[USE_SKILL] = tool
                continue
            if not self.registry.has(permission.name):
                logger.warning(
                    "Agent %s 配置了未注册的工具：%s", profile.id, permission.name
                )
                continue
            tools[permission.name] = self.registry.get(permission.name)
        return tools

    def schemas_for(self, profile: AgentProfile) -> list[dict[str, Any]]:
        return [tool.to_openai_tool() for tool in self.tools_for(profile).values()]

    def max_calls_for(self, profile: AgentProfile) -> dict[str, int]:
        return {
            permission.name: permission.max_calls_per_task
            for permission in profile.tool_permissions
        }

    def _build_use_skill_tool(
        self, profile: AgentProfile, context: ToolContext | None = None
    ) -> ToolDefinition | None:
        skill_names = [skill.name for skill in skills_registry.for_agent(profile.id)]
        if not skill_names:
            return None

        async def handler(arguments: dict[str, Any]) -> Any:
            skill_name = str(arguments.get("skill", ""))
            inputs = arguments.get("input")
            if not isinstance(inputs, dict):
                # 兼容模型把 Skill 字段直接放在顶层的情况，避免无谓失败
                inputs = {
                    key: value
                    for key, value in arguments.items()
                    if key not in {"skill", "input", "result", "repair_attempts"}
                }
            try:
                loaded = skill_loader.load(profile, skill_name)
                skills_registry.validate_inputs(profile, skill_name, inputs)
            except (
                SkillInputError,
                SkillPermissionError,
                SkillDisabledError,
                SkillNotFoundError,
            ) as exc:
                # 转成 ValueError，让 ToolExecutor 标记为 validation 且不消耗配额
                raise ValueError(str(exc)) from exc

            result = arguments.get("result")
            if result is None:
                return loaded.to_payload()

            repair_attempts = int(arguments.get("repair_attempts") or 0)
            executed = (
                sorted(
                    name
                    for name in context.success_counts
                    if name != USE_SKILL
                )
                if context is not None
                else []
            )
            evaluation = skill_evaluator.evaluate(
                loaded.skill,
                result,
                run=SkillRun(
                    skill=loaded.skill.name,
                    status="tools_completed",
                    executed_tools=executed,
                ),
                repair_attempts=repair_attempts,
            )
            # 结果提交只回传校验结论，避免重复回灌完整方法论造成 token 膨胀
            return {
                "skill": loaded.skill.name,
                "skill_id": loaded.skill.id,
                "version": loaded.skill.version,
                "status": evaluation.status,
                "evaluation": evaluation.to_payload(),
                "required_fields": loaded.required_fields,
                "note": (
                    "结果已通过机器校验；事实正确性仍需证据支持。"
                    if evaluation.status == "passed"
                    else "结果未通过校验，请按 issues 修复后重新提交。"
                ),
            }

        lines = []
        for skill in profile.skills:
            if skill.name not in skill_names:
                continue
            required = "、".join(skill.required_inputs) or "无"
            lines.append(
                f"- {skill.name}（{skill.category}）：{skill.description}；"
                f"何时用：{skill.when_to_use or '按需'}；必填参数：{required}"
            )
        catalog = "\n".join(lines)
        return ToolDefinition(
            name=USE_SKILL,
            description=(
                "加载你专属的 Skill 方法论，或提交结构化结果接受机器校验。"
                "只传 skill+input 时返回完整步骤、检查点、所需工具与输出契约，"
                "状态为 methodology_ready，不代表执行成功；完成任务后再调用一次并传入 "
                "result，系统会按 output_schema、必填字段、质量规则与工具证据校验。"
                "可用 Skill（必须带齐必填参数）：\n"
                f"{catalog}"
            ),
            parameters={
                "type": "object",
                "properties": {
                    "skill": {
                        "type": "string",
                        "enum": skill_names,
                        "description": "只能选择你自己拥有的 Skill",
                    },
                    "input": {
                        "type": "object",
                        "description": (
                            "Skill 的输入参数；请按所选 Skill 的「必填参数」填写，"
                            "例如 concept_explanation 需要 concept。"
                        ),
                        "additionalProperties": True,
                    },
                    "result": {
                        "type": "object",
                        "description": (
                            "按 Skill 的 output_schema 提交的结构化结果；"
                            "缺失或不合法时返回 issues，可按提示修复后重试。"
                        ),
                        "additionalProperties": True,
                    },
                    "repair_attempts": {
                        "type": "integer",
                        "minimum": 0,
                        "maximum": 5,
                        "description": "本次结果已修复的次数；用于限制无限重试",
                    },
                },
                "required": ["skill"],
                "additionalProperties": True,
            },
            handler=handler,
            timeout_seconds=5.0,
            category="skill",
            error_policy=(
                "缺少必填参数时返回 validation 错误与缺失字段，模型可补齐后重试；"
                "重试不消耗调用配额。"
            ),
        )


tool_permission_manager = ToolPermissionManager()
