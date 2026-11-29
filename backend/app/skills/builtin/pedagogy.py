"""教学迁移与错误认知 Skills（P5 第二批）。

面向学习者：把知识迁移到新情境，并识别、纠正错误认知。
不掌握学习者真实测评数据时只给出可自检的方法与练习。
"""

from __future__ import annotations

from app.skills.base import SkillExecution, build_execution
from app.skills.quality import min_items, min_length, required

_LIMIT = "只提供教学设计与自检方法，不掌握学习者的真实测评数据"

SKILLS: dict[str, dict] = {
    "learning_transfer": {
        "category": "transfer",
        "description": "把已学概念迁移到新情境：近迁移、远迁移与适用边界",
        "when_to_use": "学习者会做题但不会应用，或需要举一反三时",
        "trigger_conditions": ["迁移", "举一反三", "应用到", "换个场景", "学以致用"],
        "input_schema": {
            "type": "object",
            "properties": {
                "concept": {"type": "string", "description": "已学的概念或方法"},
                "target": {"type": "string", "description": "希望迁移到的新情境"},
            },
            "required": ["concept"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "near_transfer": {"type": "array", "items": {"type": "string"}},
                "far_transfer": {"type": "array", "items": {"type": "string"}},
                "boundary": {"type": "string"},
                "practice_task": {"type": "string"},
                "feedback": {"type": "string"},
            },
            "required": ["near_transfer", "far_transfer", "boundary", "practice_task", "feedback"],
        },
        "steps": [
            "提炼概念的可迁移结构：条件、机制与结论形式",
            "给出一个相近情境的近迁移例子",
            "给出一个学科外或生活情境的远迁移例子",
            "说明迁移失效的边界条件",
            "设计一道练习，并给出判断是否迁移成功的标准",
        ],
        "checks": [
            "迁移例子是否共享机制而非表面相似",
            "是否说明边界，避免过度推广",
            "练习是否能区分真迁移与套用术语",
        ],
        "required_tools": [],
        "quality_rules": [
            min_items("near_transfer", 1, "至少给出一个近迁移例子"),
            min_items("far_transfer", 1, "至少给出一个远迁移例子"),
            min_length("boundary", 10, "必须说明迁移失效的边界"),
            min_length("practice_task", 10, "必须给出可执行的迁移练习"),
            required("feedback", "必须给出判断迁移是否成功的标准"),
        ],
        "limitations": [_LIMIT, "迁移难度取决于学习者已有知识结构"],
        "examples": ["把机会成本迁移到时间管理", "把供需分析迁移到招聘市场"],
    },
    "misconception_detection": {
        "category": "misconception",
        "description": "识别表述中的错误认知，说明成因并给出可检验的纠正方式",
        "when_to_use": "学习者表述中出现常见误解或概念混淆时",
        "trigger_conditions": ["误解", "错误认识", "想当然", "常见错误", "纠正", "误区"],
        "input_schema": {
            "type": "object",
            "properties": {
                "statement": {"type": "string", "description": "待检查的理解或表述"},
            },
            "required": ["statement"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "misconceptions": {"type": "array", "items": {"type": "string"}},
                "root_cause": {"type": "array", "items": {"type": "string"}},
                "correction": {"type": "string"},
                "check_question": {"type": "string"},
            },
            "required": ["misconceptions", "root_cause", "correction", "check_question"],
        },
        "steps": [
            "准确复述学习者的原表述，不先否定",
            "指出其中与定义或证据冲突的具体部分",
            "分析误解来源：类比误用、术语混淆或遗漏条件",
            "给出正确表述，并保留原表述中合理的部分",
            "设计一个能区分正确与错误理解的自检问题",
        ],
        "checks": [
            "是否针对具体表述而不是笼统说错了",
            "纠正是否说明了为什么原理解不成立",
            "自检问题是否能暴露同一误解",
        ],
        "required_tools": [],
        "quality_rules": [
            min_items("misconceptions", 1, "至少指出一个具体误解"),
            min_items("root_cause", 1, "至少分析一个误解来源"),
            min_length("correction", 15, "必须给出可替代的正确表述"),
            min_length("check_question", 8, "必须给出可自检的问题"),
        ],
        "limitations": [_LIMIT, "只能基于文本判断，不能诊断学习者的完整知识结构"],
        "examples": ["纠正“相关就是因果”的理解", "指出把平均数当边际量的错误"],
    },
}

_CHECKS: dict[str, list[str]] = {name: list(spec["checks"]) for name, spec in SKILLS.items()}


def run(skill, inputs: dict) -> SkillExecution:
    spec = SKILLS.get(skill.name)
    if spec is None:
        raise ValueError(f"教学迁移模块不支持 Skill：{skill.name}")
    return build_execution(
        skill,
        inputs,
        list(spec["steps"]),
        list(_CHECKS[skill.name]),
    )


__all__ = ["SKILLS", "run"]
