"""Skill Planner：根据任务选择 Skill 组合与执行顺序。

规划只回答「是否值得用 Skill、用哪几个、按什么顺序、还缺什么」，
不执行 Skill，也不强制每个任务都调用 Skill。执行由 SkillExecutor 完成。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.agents.config import AgentProfile
from app.skills.registry import SkillMatch, skills_registry

# 认知流程上的先后：先拆解/整理，再解释与推理，最后核验与总结
_CATEGORY_ORDER = {
    "decomposition": 0,
    "organization": 0,
    "research_question": 0,
    "moderation": 0,
    "summarization": 1,
    "concept": 2,
    "literature": 2,
    "theory": 3,
    "research_method": 3,
    "logic": 4,
    "assumption": 4,
    "research_design": 4,
    "hypothesis": 5,
    "critique": 5,
    "exploration": 5,
    "prediction": 5,
    "debate": 5,
    "challenge": 5,
    "interdisciplinary": 5,
    "verification": 6,
    "evaluation": 6,
    "diagnosis": 6,
    "research_review": 6,
    "misconception": 6,
    "pedagogy": 7,
    "scaffolding": 7,
    "adaptation": 7,
    "analogy": 7,
    "perspective": 8,
    "writing": 8,
    "collaboration": 8,
    "transfer": 8,
    "synthesis": 8,
    "citation": 9,
}


@dataclass(slots=True)
class SkillPlanStep:
    skill: str
    category: str
    order: int
    reason: str
    score: float
    required_inputs: list[str]
    missing_inputs: list[str]
    required_tools: list[str]

    def to_payload(self) -> dict[str, Any]:
        return {
            "skill": self.skill,
            "category": self.category,
            "order": self.order,
            "reason": self.reason,
            "score": round(self.score, 3),
            "required_inputs": self.required_inputs,
            "missing_inputs": self.missing_inputs,
            "required_tools": self.required_tools,
        }


@dataclass(slots=True)
class SkillPlan:
    agent_id: str
    query: str
    should_use_skills: bool
    steps: list[SkillPlanStep] = field(default_factory=list)
    required_tools: list[str] = field(default_factory=list)
    missing_inputs: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_payload(self) -> dict[str, Any]:
        return {
            "agent_id": self.agent_id,
            "query": self.query,
            "should_use_skills": self.should_use_skills,
            "steps": [step.to_payload() for step in self.steps],
            "required_tools": self.required_tools,
            "missing_inputs": self.missing_inputs,
            "notes": self.notes,
        }


def _ordered(step: SkillPlanStep) -> tuple[int, float]:
    return (step.order, -step.score)


class SkillPlanner:
    def __init__(self, min_score: float = 0.3) -> None:
        self.min_score = min_score

    def plan(
        self,
        profile: AgentProfile,
        query: str,
        inputs: dict[str, Any] | None = None,
        limit: int = 3,
    ) -> SkillPlan:
        payload = inputs or {}
        matches = skills_registry.match(profile, query, limit=max(limit * 2, limit))
        if not matches or matches[0].score < self.min_score:
            return SkillPlan(
                agent_id=profile.id,
                query=query,
                should_use_skills=False,
                notes=[
                    "未发现足够相关的 Skill；本任务可以不调用 Skill，直接回答或按需调用工具。"
                ],
            )

        selected: list[SkillPlanStep] = []
        seen_categories: set[str] = set()
        for match in matches:
            if match.skill.category in seen_categories:
                continue
            seen_categories.add(match.skill.category)
            selected.append(self._to_step(match, payload))
            if len(selected) >= limit:
                break

        selected.sort(key=_ordered)
        required_tools: list[str] = []
        missing_inputs: list[str] = []
        for step in selected:
            for tool in step.required_tools:
                if tool not in required_tools:
                    required_tools.append(tool)
            for item in step.missing_inputs:
                if item not in missing_inputs:
                    missing_inputs.append(item)

        notes: list[str] = []
        if missing_inputs:
            notes.append(
                "规划所需输入尚未提供："
                + "、".join(missing_inputs)
                + "；应先向用户确认，不能凭空补全。"
            )
        if len(selected) > 1:
            notes.append(f"该任务组合了 {len(selected)} 个 Skill，按 order 依次执行。")
        if required_tools:
            notes.append("执行时必须真实调用：" + "、".join(required_tools) + "。")

        return SkillPlan(
            agent_id=profile.id,
            query=query,
            should_use_skills=True,
            steps=selected,
            required_tools=required_tools,
            missing_inputs=missing_inputs,
            notes=notes,
        )

    @staticmethod
    def _to_step(match: SkillMatch, inputs: dict[str, Any]) -> SkillPlanStep:
        skill = match.skill
        missing = [
            field_name
            for field_name in skill.required_inputs
            if field_name not in inputs or inputs[field_name] in (None, "", [], {})
        ]
        return SkillPlanStep(
            skill=skill.name,
            category=skill.category,
            order=_CATEGORY_ORDER.get(skill.category, 9),
            reason=match.reason,
            score=match.score,
            required_inputs=list(skill.required_inputs),
            missing_inputs=missing,
            required_tools=list(skill.required_tools),
        )


skill_planner = SkillPlanner()
