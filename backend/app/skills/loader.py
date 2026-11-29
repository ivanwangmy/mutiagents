"""Skill Loader：按需加载完整方法论与输出契约。

Discovery 只返回「有哪些候选」；真正决定执行前，必须通过 Loader 取到
完整步骤、检查点、所需工具、输出字段与机器校验契约，避免只凭名称或
一段 Prompt 就认定 Skill 已被执行。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.agents.config import AgentProfile, SkillSpec
from app.skills.registry import (
    SkillDisabledError,
    SkillNotFoundError,
    SkillPermissionError,
    skills_registry,
)


@dataclass(slots=True)
class LoadedSkill:
    skill: SkillSpec
    steps: list[str]
    checks: list[str]
    output_fields: list[str]
    required_fields: list[str]
    output_schema: dict[str, Any]
    input_schema: dict[str, Any]
    required_inputs: list[str]
    required_tools: list[str]
    quality_rules: list[dict[str, Any]] = field(default_factory=list)
    error_handling: str = ""
    limitations: list[str] = field(default_factory=list)

    @property
    def evaluation_contract(self) -> dict[str, Any]:
        return {
            "output_schema": self.output_schema,
            "required_fields": self.required_fields,
            "quality_rules": self.quality_rules,
            "required_tools": self.required_tools,
            "submit_hint": (
                "完成任务后再次调用 use_skill，传入 input 与结构化 result；"
                "系统会按 output_schema、必填字段、质量规则与工具证据做机器校验。"
            ),
        }

    def to_payload(self) -> dict[str, Any]:
        return {
            "skill": self.skill.name,
            "skill_id": self.skill.id,
            "version": self.skill.version,
            "category": self.skill.category,
            "description": self.skill.description,
            "status": "methodology_ready",
            "inputs": self.input_schema,
            "required_inputs": self.required_inputs,
            "required_tools": self.required_tools,
            "steps": self.steps,
            "checks": self.checks,
            "output_fields": self.output_fields,
            "quality_rules": self.quality_rules,
            "evaluation_contract": self.evaluation_contract,
            "error_handling": self.error_handling,
            "limitations": self.limitations,
            "note": (
                "已加载方法论，但尚未提交结构化结果，不能视为执行成功。"
                if not self.required_tools
                else "请先真实调用 required_tools，再提交结构化结果。"
            ),
        }


class SkillLoader:
    def load(self, profile: AgentProfile, name: str) -> LoadedSkill:
        skill, handler = skills_registry.get(name)
        if profile.id not in skill.applicable_agents:
            raise SkillPermissionError(f"{profile.id} 无权加载 Skill：{name}")
        if not skills_registry.is_enabled(name):
            raise SkillDisabledError(f"Skill 已停用：{name}")
        execution = handler(skill, {})
        steps = list(skill.execution_steps) or list(execution.steps)
        if not steps:
            raise RuntimeError(f"Skill {name} 没有可执行步骤")
        properties = list((skill.output_schema.get("properties") or {}).keys())
        required_fields = [
            str(item) for item in (skill.output_schema.get("required") or properties)
        ]
        return LoadedSkill(
            skill=skill,
            steps=steps,
            checks=list(execution.checks),
            output_fields=list(execution.output_fields) or properties,
            required_fields=required_fields,
            output_schema=skill.output_schema,
            input_schema=skill.input_schema,
            required_inputs=skill.required_inputs,
            required_tools=list(skill.required_tools),
            quality_rules=[dict(rule) for rule in skill.quality_rules],
            error_handling=execution.error_handling,
            limitations=list(execution.limitations),
        )

    def load_many(
        self, profile: AgentProfile, names: list[str]
    ) -> list[LoadedSkill]:
        loaded: list[LoadedSkill] = []
        for name in names:
            loaded.append(self.load(profile, name))
        return loaded


skill_loader = SkillLoader()

__all__ = [
    "LoadedSkill",
    "SkillLoader",
    "SkillDisabledError",
    "SkillNotFoundError",
    "SkillPermissionError",
    "skill_loader",
]
