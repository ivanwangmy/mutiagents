"""跨学科与知识综合 Skills（P5 第四批）。

跨学科推理要求说明各学科贡献的机制、接口与冲突，而不是名词拼贴；
知识综合要求区分来源、共识、冲突与证据质量。
"""

from __future__ import annotations

from app.skills.base import SkillExecution, build_execution
from app.skills.quality import min_items, min_length, required

_LIMIT = "只提供跨学科整合框架，领域事实仍需各自学科的来源与数据"

SKILLS: dict[str, dict] = {
    "interdisciplinary_reasoning": {
        "category": "interdisciplinary",
        "description": "整合两个以上学科的视角，说明接口、冲突与综合结论",
        "when_to_use": "问题同时涉及多个学科，需要真正的跨学科分析时",
        "trigger_conditions": ["跨学科", "多学科", "结合", "交叉", "经济学与", "技术与"],
        "input_schema": {
            "type": "object",
            "properties": {
                "question": {"type": "string", "description": "跨学科问题"},
                "disciplines": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "涉及的学科",
                },
            },
            "required": ["question"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "disciplines": {"type": "array", "items": {"type": "string"}},
                "bridges": {"type": "array", "items": {"type": "string"}},
                "mechanisms": {"type": "array", "items": {"type": "string"}},
                "conflicts": {"type": "array", "items": {"type": "string"}},
                "synthesis": {"type": "string"},
            },
            "required": ["disciplines", "bridges", "mechanisms", "conflicts", "synthesis"],
        },
        "steps": [
            "明确问题涉及哪两个以上学科及各自要回答的部分",
            "找出学科之间的接口：共享变量、约束或机制",
            "分别说明各学科的解释机制，避免只换术语",
            "指出学科假设冲突或结论不一致之处",
            "给出综合结论，并标注仍依赖单一学科证据的部分",
        ],
        "checks": [
            "是否真的发生了机制整合，而不是并列罗列",
            "是否识别了学科之间的假设冲突",
            "综合结论是否超出任一学科单独能支持的范围",
        ],
        "required_tools": [],
        "quality_rules": [
            min_items("disciplines", 2, "至少涉及两个学科"),
            min_items("bridges", 2, "至少指出两处学科接口"),
            min_items("mechanisms", 2, "至少说明两条跨学科机制"),
            min_items("conflicts", 1, "至少指出一处学科间冲突"),
            min_length("synthesis", 15, "必须给出跨学科综合结论"),
        ],
        "limitations": [_LIMIT, "不替代各学科的专家审查"],
        "examples": ["分析算法定价的经济与伦理影响", "讨论脑科学与教育评价的结合"],
    },
    "knowledge_synthesis": {
        "category": "synthesis",
        "description": "综合多个来源：提取主题、对齐共识、保留冲突并评估证据",
        "when_to_use": "手头有多份资料或观点，需要形成可靠综述时",
        "trigger_conditions": ["综合", "多来源", "整合资料", "归纳", "知识综合", "材料汇总"],
        "input_schema": {
            "type": "object",
            "properties": {
                "sources": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "来源摘要、观点或资料条目",
                },
            },
            "required": ["sources"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "themes": {"type": "array", "items": {"type": "string"}},
                "agreements": {"type": "array", "items": {"type": "string"}},
                "conflicts": {"type": "array", "items": {"type": "string"}},
                "evidence_quality": {"type": "string"},
                "synthesis": {"type": "string"},
                "gaps": {"type": "array", "items": {"type": "string"}},
            },
            "required": [
                "themes",
                "agreements",
                "conflicts",
                "evidence_quality",
                "synthesis",
                "gaps",
            ],
        },
        "steps": [
            "给每个来源编号，记录其主张与证据类型",
            "按主题聚类，而不是按来源逐条复述",
            "标出多来源一致的结论与相互冲突的结论",
            "评估证据质量：样本、来源权威性、时效与可核验性",
            "给出综合结论并列出仍缺的信息",
        ],
        "checks": [
            "是否标明每条结论来自哪些来源",
            "是否避免把弱证据与强证据等权处理",
            "冲突处是否保留而不强行统一",
        ],
        "required_tools": [],
        "quality_rules": [
            min_items("themes", 2, "至少归纳两个主题"),
            min_items("agreements", 1, "至少总结一条一致结论"),
            min_items("conflicts", 1, "至少保留一处冲突或差异"),
            min_length("evidence_quality", 10, "必须评估来源证据质量"),
            min_length("synthesis", 15, "必须给出综合结论"),
            min_items("gaps", 1, "至少指出一处信息缺口"),
        ],
        "limitations": [_LIMIT, "来源本身不可靠时综合结论也会受限"],
        "examples": ["综合三份报告对在线教育效果的结论", "合并课堂讨论中的多方资料"],
    },
}

_CHECKS: dict[str, list[str]] = {name: list(spec["checks"]) for name, spec in SKILLS.items()}


def run(skill, inputs: dict) -> SkillExecution:
    spec = SKILLS.get(skill.name)
    if spec is None:
        raise ValueError(f"跨学科模块不支持 Skill：{skill.name}")
    return build_execution(
        skill,
        inputs,
        list(spec["steps"]),
        list(_CHECKS[skill.name]),
    )


__all__ = ["SKILLS", "run"]
