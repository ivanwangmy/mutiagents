"""Skill 元数据目录。

persona 只声明「技能做什么」；版本、分类、所需工具、质量规则与能力边界
集中在这里维护，避免 18 个技能在 YAML 中重复堆放相同字段。新增 Skill 时
必须在此登记，否则加载失败。
"""

from __future__ import annotations

from typing import Any


def _required(field: str, message: str) -> dict[str, Any]:
    return {"type": "required_field", "field": field, "message": message}


def _min_items(field: str, minimum: int, message: str) -> dict[str, Any]:
    return {
        "type": "min_items",
        "field": field,
        "min": minimum,
        "message": message,
    }


def _min_length(field: str, minimum: int, message: str) -> dict[str, Any]:
    return {
        "type": "min_length",
        "field": field,
        "min": minimum,
        "message": message,
    }


_COMMON_LIMIT = "只提供方法论步骤与检查点，不访问外部知识库、数据库或网络"

SKILL_METADATA: dict[str, dict[str, Any]] = {
    # Alex · 教师
    "concept_explanation": {
        "category": "concept",
        "version": "1.0.0",
        "limitations": [_COMMON_LIMIT, "不替代教材中的标准定义与术语表"],
        "quality_rules": [
            _min_length("definition", 10, "定义需要具体到可检验，不能只有同义反复"),
            _min_items("boundaries", 1, "至少说明一条适用边界"),
            _min_items("confusions", 1, "至少对比一个容易混淆的邻近概念"),
        ],
    },
    "theory_analysis": {
        "category": "theory",
        "version": "1.0.0",
        "limitations": [_COMMON_LIMIT, "不提供领域专属模型参数或实证数据"],
        "quality_rules": [
            _min_items("premises", 1, "必须显式写出前提假设"),
            _min_items("reasoning", 2, "推理链至少包含两步"),
            _required("conclusion", "必须给出结论，并说明其强度"),
        ],
    },
    "logical_reasoning": {
        "category": "logic",
        "version": "1.0.0",
        "limitations": [_COMMON_LIMIT, "只能检查形式结构，不能判断事实真伪"],
        "quality_rules": [
            _min_items("issues", 1, "至少定位一个具体逻辑问题"),
            _required("repair", "必须给出可执行的修复方案"),
        ],
    },
    "knowledge_verification": {
        "category": "verification",
        "version": "1.0.0",
        "limitations": [_COMMON_LIMIT, "无法联网核查，只给出核查路径与证据类型"],
        "quality_rules": [
            _required("status", "必须区分已证实、待核实与不可证实"),
            _required("verification_path", "必须给出可执行的核查路径"),
        ],
    },
    "teaching_guidance": {
        "category": "pedagogy",
        "version": "1.0.0",
        "limitations": [_COMMON_LIMIT, "不掌握学习者的真实测评数据"],
        "quality_rules": [
            _min_items("steps", 2, "至少给出两个有先后依赖的学习步骤"),
            _required("check_question", "必须给出可暴露误解的自检问题"),
        ],
    },
    "answer_evaluation": {
        "category": "evaluation",
        "version": "1.0.0",
        "limitations": [_COMMON_LIMIT, "评价基于公开论证，不评价发言者本人"],
        "quality_rules": [
            _min_items("strengths", 1, "至少指出一处成立的部分"),
            _min_items("gaps", 1, "至少指出一处证据或推理缺口"),
            _required("verdict", "必须给出与所列证据一致的总体判断"),
        ],
    },
    # Mia · 助教
    "knowledge_organization": {
        "category": "organization",
        "version": "1.0.0",
        "limitations": [_COMMON_LIMIT, "整理结果依赖输入信息的完整度"],
        "quality_rules": [
            _min_items("structure", 1, "至少给出一层知识结构"),
            _required("key_takeaway", "必须提炼一句话要点"),
        ],
    },
    "problem_decomposition": {
        "category": "decomposition",
        "version": "1.0.0",
        "limitations": [_COMMON_LIMIT, "拆解粒度需要结合具体课程目标调整"],
        "quality_rules": [
            _min_items("sub_questions", 2, "至少拆出两个可独立回答的子问题"),
            _required("order_reason", "必须说明先回答哪一个以及理由"),
        ],
    },
    "learning_assistance": {
        "category": "scaffolding",
        "version": "1.0.0",
        "limitations": [_COMMON_LIMIT, "不替代针对性的人工诊断"],
        "quality_rules": [
            _min_items("steps", 2, "至少给出两个分步解释"),
            _required("practice", "必须给出一道即时练习"),
        ],
    },
    "information_summarization": {
        "category": "summarization",
        "version": "1.0.0",
        "limitations": [_COMMON_LIMIT, "只总结公开讨论记录，不推断未发言的立场"],
        "quality_rules": [
            _min_items("agreed", 1, "至少列出一点已达成一致的要点"),
            _min_items("disputed", 1, "必须保留分歧而不是强行统一"),
            _min_items("open_questions", 1, "至少留下一个待回答的问题"),
        ],
    },
    "knowledge_gap_detection": {
        "category": "diagnosis",
        "version": "1.0.0",
        "limitations": [_COMMON_LIMIT, "盲区判断是启发式的，需要学习者确认"],
        "quality_rules": [
            _min_items("gaps", 1, "至少定位一个具体缺口"),
            _required("fix", "必须给出最小补充方案"),
        ],
    },
    "explanation_adaptation": {
        "category": "adaptation",
        "version": "1.0.0",
        "limitations": [_COMMON_LIMIT, "缺少学习者长期画像时只能做保守调整"],
        "quality_rules": [
            _required("adaptation", "必须说明具体调整了什么"),
            _required("example", "必须给出贴近听众经验的例子"),
        ],
    },
    # Ethan · 学生
    "curiosity_exploration": {
        "category": "exploration",
        "version": "1.0.0",
        "limitations": [_COMMON_LIMIT, "提出的是待验证问题，不是研究结论"],
        "quality_rules": [
            _required("question", "必须提出与主题相关的具体问题"),
            _required("why_it_matters", "必须说明问题的讨论价值"),
        ],
    },
    "critical_questioning": {
        "category": "critique",
        "version": "1.0.0",
        "limitations": [_COMMON_LIMIT, "质疑需要对方给出可回应的具体论点"],
        "quality_rules": [
            _required("challenge", "质疑必须针对具体论断而非个人"),
            _required("evidence_needed", "必须说明需要什么证据才能支持原论断"),
        ],
    },
    "assumption_detection": {
        "category": "assumption",
        "version": "1.0.0",
        "limitations": [_COMMON_LIMIT, "隐含假设的识别依赖论证文本的完整度"],
        "quality_rules": [
            _min_items("assumptions", 1, "至少列出一条隐含假设"),
            _required("test", "必须设计可操作的检验方案"),
        ],
    },
    "interdisciplinary_association": {
        "category": "analogy",
        "version": "1.0.0",
        "limitations": [_COMMON_LIMIT, "类比只用于启发，不能当作证据"],
        "quality_rules": [
            _required("analogy", "必须说明类比对应的关键要素"),
            _required("limit", "必须指出类比失效的边界"),
        ],
    },
    "alternative_hypothesis": {
        "category": "hypothesis",
        "version": "1.0.0",
        "limitations": [_COMMON_LIMIT, "不提供区分性证据的实际采集"],
        "quality_rules": [
            _required("hypothesis", "必须提出能解释同一现象的其他原因"),
            _required("distinguishing_evidence", "必须指出能区分不同解释的证据"),
        ],
    },
    "student_perspective_evaluation": {
        "category": "perspective",
        "version": "1.0.0",
        "limitations": [_COMMON_LIMIT, "代表的是模拟学习者视角，不是真实学情数据"],
        "quality_rules": [
            _min_items("confusing_parts", 1, "至少指出一个仍然模糊的地方"),
            _required("self_explanation", "必须用自己的话复述关键内容"),
        ],
    },
}
