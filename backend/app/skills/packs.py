"""领域 Skill 包：按学科组织能力，供各 Agent 按需加载。

persona 只声明加入哪些包（skill_packs）与工具权限；Skill 的完整定义
（输入/输出契约、执行步骤、所需工具、质量规则）集中在领域模块中，
避免 30+ 个 Skill 在三个 YAML 里重复堆放。
"""

from __future__ import annotations

from types import ModuleType

from app.agents.config import SkillSpec
from app.skills.builtin import (
    ai_cs,
    collaboration,
    data_science,
    economics,
    interdisciplinary,
    pedagogy,
    research,
)

_DOMAINS: dict[str, tuple[ModuleType, str]] = {
    "economics": (economics, "app.skills.builtin.economics:run"),
    "ai": (ai_cs, "app.skills.builtin.ai_cs:run"),
    "data": (data_science, "app.skills.builtin.data_science:run"),
    "research": (research, "app.skills.builtin.research:run"),
    "pedagogy": (pedagogy, "app.skills.builtin.pedagogy:run"),
    "collaboration": (collaboration, "app.skills.builtin.collaboration:run"),
    "interdisciplinary": (
        interdisciplinary,
        "app.skills.builtin.interdisciplinary:run",
    ),
}

SKILL_PACKS: dict[str, list[str]] = {
    # Alex：理论分析与量化评估
    "economics_method": [
        "microeconomics_analysis",
        "macroeconomics_analysis",
        "econometric_analysis",
        "cost_benefit_analysis",
    ],
    # 数字化与平台经济：三个 Agent 都可从各自视角使用
    "economics_digital": [
        "digital_economy_analysis",
        "platform_economy_analysis",
    ],
    # Ethan：用微观与平台案例检验结论
    "economics_critical": [
        "microeconomics_analysis",
        "digital_economy_analysis",
        "platform_economy_analysis",
    ],
    # Alex / Ethan：AI 机制、系统与代码
    "ai_core": [
        "ai_concept_analysis",
        "machine_learning_analysis",
        "llm_mechanism_explanation",
        "agent_architecture_analysis",
        "code_explanation",
    ],
    # 面向学习者的 AI 概念与机制解释（通用教学能力，不限定专业）
    "ai_literacy": [
        "ai_concept_analysis",
        "llm_mechanism_explanation",
    ],
    # Alex / Ethan：数据分析全流程（需 statistics 工具）
    "data_analysis": [
        "exploratory_data_analysis",
        "statistical_analysis",
        "regression_analysis",
        "data_interpretation",
    ],
    # 数据清洗需要真实执行 Python
    "data_prep": ["data_cleaning"],
    # Alex：研究方法与学术实践
    "research_methods": [
        "research_question_design",
        "research_method_selection",
        "research_design",
        "research_quality_review",
    ],
    "academic_practice": [
        "literature_review",
        "academic_writing",
        "citation_management",
    ],
    # 学习迁移、误区识别与讨论协调（通用教学能力，不限定专业）
    "learning_support": [
        "learning_transfer",
        "misconception_detection",
    ],
    "discussion_facilitation": [
        "discussion_moderation",
        "collaborative_synthesis",
        "knowledge_synthesis",
    ],
    # Alex / Ethan：辩论、观点质疑、跨学科与综合
    "critical_debate": [
        "academic_debate",
        "viewpoint_challenge",
        "interdisciplinary_reasoning",
        "knowledge_synthesis",
    ],
}


def build_pack_skills(packs: list[str], agent_id: str) -> list[SkillSpec]:
    """把 Agent 选择的 Skill 包展开为完整 SkillSpec 列表。"""
    skills: list[SkillSpec] = []
    seen: set[str] = set()
    for pack in packs:
        names = SKILL_PACKS.get(pack)
        if names is None:
            raise RuntimeError(f"未知的 Skill 包：{pack}（可用：{sorted(SKILL_PACKS)}）")
        for name in names:
            if name in seen:
                continue
            seen.add(name)
            skills.append(_build_skill(name, agent_id))
    return skills


def _build_skill(name: str, agent_id: str) -> SkillSpec:
    for module, logic in _DOMAINS.values():
        spec = module.SKILLS.get(name)
        if spec is None:
            continue
        return SkillSpec(
            name=name,
            id=name,
            version="1.0.0",
            category=spec["category"],
            description=spec["description"],
            applicable_agents=[agent_id],
            execution_logic=logic,
            when_to_use=spec.get("when_to_use", ""),
            trigger_conditions=list(spec.get("trigger_conditions") or []),
            input_schema=spec["input_schema"],
            output_schema=spec["output_schema"],
            execution_steps=list(spec.get("steps") or []),
            required_tools=list(spec.get("required_tools") or []),
            quality_rules=[dict(rule) for rule in spec.get("quality_rules") or []],
            limitations=list(spec.get("limitations") or []),
            examples=list(spec.get("examples") or []),
        )
    raise RuntimeError(f"Skill 包引用了未定义的领域 Skill：{name}")


__all__ = ["SKILL_PACKS", "build_pack_skills"]
