"""研究与学术 Skills（P5 第一批）。

覆盖选题、文献综述、方法选择、研究设计、学术写作、引用整理与研究质量审查。
Handler 只把方法与契约交给模型；文献与引用类 Skill 必须取得真实工具证据，
由 evaluator 校验，禁止凭记忆编造文献。
"""

from __future__ import annotations

from app.skills.base import SkillExecution, build_execution
from app.skills.quality import required, required_any, min_items, min_length

_LIMIT_METHOD = "只提供研究设计方法，不替代真实数据采集与伦理审查"
_LIMIT_EVIDENCE = "未取得真实文献或数据时必须标注为待核实，不能写成已证实结论"

SKILLS: dict[str, dict] = {
    "research_question_design": {
        "category": "research_question",
        "description": "把模糊兴趣收敛为可研究的问题：明确范围、可回答性与价值",
        "when_to_use": "用户要选题、确定研究问题或判断题目是否可行时",
        "trigger_conditions": ["选题", "研究问题", "题目", "研究什么", "研究主题"],
        "input_schema": {
            "type": "object",
            "properties": {
                "topic": {"type": "string", "description": "研究兴趣或初步题目"},
                "context": {"type": "string", "description": "课程、数据或现实背景"},
            },
            "required": ["topic"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "research_question": {"type": "string"},
                "scope": {"type": "array", "items": {"type": "string"}},
                "sub_questions": {"type": "array", "items": {"type": "string"}},
                "criteria": {"type": "array", "items": {"type": "string"}},
                "feasibility_note": {"type": "string"},
            },
            "required": [
                "research_question",
                "scope",
                "sub_questions",
                "criteria",
                "feasibility_note",
            ],
        },
        "steps": [
            "把兴趣改写成含对象、变量与关系的可回答问题",
            "界定范围：时间、地区、对象与不研究的部分",
            "拆出 2-3 个可独立回答的子问题",
            "用重要性、可行性、可检验性与伦理风险四项标准评估",
            "指出数据可得性与研究边界，数据不足时明确标注",
        ],
        "checks": [
            "研究问题是否具体到可以设计数据收集方案",
            "是否排除了不可检验或过于宽泛的表述",
            "是否说明范围限制与可行性来源",
        ],
        "required_tools": [],
        "quality_rules": [
            min_length("research_question", 10, "研究问题必须具体，不能只重复主题词"),
            min_items("scope", 2, "至少界定两条研究范围"),
            min_items("sub_questions", 2, "至少拆出两个可回答的子问题"),
            min_items("criteria", 2, "至少用两条标准评估研究问题"),
            min_length("feasibility_note", 15, "必须说明数据或条件上的可行性"),
        ],
        "limitations": [_LIMIT_METHOD, "研究价值最终需要文献与数据支撑，不能凭主观判断"],
        "examples": ["把“AI 与教育”收敛为可研究问题", "判断“平台经济与就业”题目是否过大"],
    },
    "literature_review": {
        "category": "literature",
        "description": "基于真实检索结果梳理研究脉络、共识、分歧与缺口",
        "when_to_use": "需要整理某主题研究进展、写文献综述或找研究缺口时",
        "trigger_conditions": ["文献", "综述", "研究进展", "已有研究", "文献回顾"],
        "input_schema": {
            "type": "object",
            "properties": {
                "topic": {"type": "string", "description": "综述主题"},
                "focus": {"type": "string", "description": "关注的理论、方法或结论"},
            },
            "required": ["topic"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "search_strategy": {"type": "string"},
                "themes": {"type": "array", "items": {"type": "string"}},
                "agreements": {"type": "array", "items": {"type": "string"}},
                "disagreements": {"type": "array", "items": {"type": "string"}},
                "gaps": {"type": "array", "items": {"type": "string"}},
                "sources": {"type": "array", "items": {"type": "string"}},
                "conclusion": {"type": "string"},
            },
            "required": [
                "search_strategy",
                "themes",
                "agreements",
                "disagreements",
                "gaps",
                "sources",
                "conclusion",
            ],
        },
        "steps": [
            "先用 academic_search 检索真实文献，记录关键词、时间范围与来源",
            "按主题而非按作者逐篇罗列，归纳 2-4 条研究脉络",
            "区分已达成共识的结论与仍有分歧的问题",
            "指出研究缺口：样本、方法、情境或机制上的空白",
            "列出可核验的文献来源；摘要未覆盖的内容不得当作全文结论",
        ],
        "checks": [
            "文献是否来自真实检索工具而非凭记忆列出",
            "是否区分共识与分歧，而不是只堆砌支持自己观点的文献",
            "研究缺口是否有文献依据",
        ],
        "required_tools": ["academic_search"],
        "quality_rules": [
            required("search_strategy", "必须说明真实检索策略与来源"),
            min_items("themes", 2, "至少归纳两条研究脉络"),
            min_items("agreements", 1, "至少总结一条研究共识"),
            min_items("disagreements", 1, "至少指出一处研究分歧"),
            min_items("gaps", 1, "至少指出一个研究缺口"),
            min_items("sources", 1, "必须列出可核验的文献来源"),
            required("conclusion", "必须给出有证据边界的综述结论"),
        ],
        "limitations": ["检索源覆盖不完整时综述会有偏", "摘要信息有限，不能替代全文精读"],
        "examples": ["整理大模型在教育中的应用研究进展", "综述平台经济就业效应的分歧"],
    },
    "research_method_selection": {
        "category": "research_method",
        "description": "根据研究问题比较候选研究方法，说明选择依据与数据要求",
        "when_to_use": "需要决定用实验、调查、案例还是计量方法时",
        "trigger_conditions": ["研究方法", "方法选择", "实验", "问卷", "案例研究", "识别策略"],
        "input_schema": {
            "type": "object",
            "properties": {
                "question": {"type": "string", "description": "要回答的研究问题"},
            },
            "required": ["question"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "candidate_methods": {"type": "array", "items": {"type": "string"}},
                "selection_criteria": {"type": "array", "items": {"type": "string"}},
                "chosen_method": {"type": "string"},
                "data_requirements": {"type": "array", "items": {"type": "string"}},
                "tradeoffs": {"type": "array", "items": {"type": "string"}},
                "conclusion": {"type": "string"},
            },
            "required": [
                "candidate_methods",
                "selection_criteria",
                "chosen_method",
                "data_requirements",
                "tradeoffs",
                "conclusion",
            ],
        },
        "steps": [
            "重述研究问题，判断它要解释相关、因果还是机制",
            "列出至少两种可行方法及其适用条件",
            "按识别能力、数据成本、外部效度与伦理风险比较",
            "确定首选方法并说明为什么淘汰其他方案",
            "列出所需数据、样本量与替代方案",
        ],
        "checks": [
            "方法是否与研究问题的推断目标匹配",
            "是否说明方法的识别假设",
            "是否给出数据不可得时的替代方案",
        ],
        "required_tools": [],
        "quality_rules": [
            min_items("candidate_methods", 2, "至少比较两种候选方法"),
            min_items("selection_criteria", 2, "至少给出两条选择标准"),
            min_length("chosen_method", 10, "必须明确选定方法及其理由"),
            min_items("data_requirements", 1, "必须说明所需数据"),
            min_items("tradeoffs", 1, "至少说明一项方法取舍"),
            required("conclusion", "必须给出有条件的结论"),
        ],
        "limitations": [_LIMIT_METHOD, "方法可行性最终取决于数据获取与实际执行条件"],
        "examples": ["研究“在线学习是否提升成绩”该用什么方法", "比较案例研究与问卷研究"],
    },
    "research_design": {
        "category": "research_design",
        "description": "把研究问题落成可执行的方案：变量、抽样、流程与威胁",
        "when_to_use": "方法已确定，需要写研究方案或实验设计时",
        "trigger_conditions": ["研究设计", "研究方案", "实验设计", "抽样", "变量", "研究流程"],
        "input_schema": {
            "type": "object",
            "properties": {
                "question": {"type": "string", "description": "研究问题"},
                "method": {"type": "string", "description": "已选方法"},
            },
            "required": ["question"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "design_type": {"type": "string"},
                "variables": {"type": "array", "items": {"type": "string"}},
                "sampling": {"type": "string"},
                "procedure": {"type": "array", "items": {"type": "string"}},
                "threats": {"type": "array", "items": {"type": "string"}},
                "ethics": {"type": "array", "items": {"type": "string"}},
            },
            "required": [
                "design_type",
                "variables",
                "sampling",
                "procedure",
                "threats",
                "ethics",
            ],
        },
        "steps": [
            "确定设计类型（实验、准实验、观察、案例、混合方法）",
            "定义自变量、因变量、控制变量与测量方式",
            "说明抽样框、样本量与分组方式",
            "写出可复现的执行流程与时间顺序",
            "列出内部效度威胁、外部效度边界与伦理事项",
        ],
        "checks": [
            "变量是否可测量且定义一致",
            "抽样与分组是否能支持推断",
            "是否识别了主要效度威胁与伦理风险",
        ],
        "required_tools": [],
        "quality_rules": [
            min_length("design_type", 8, "必须明确研究设计类型"),
            min_items("variables", 2, "至少定义自变量与因变量"),
            min_length("sampling", 10, "必须说明抽样方式与样本来源"),
            min_items("procedure", 3, "执行流程至少包含三个步骤"),
            min_items("threats", 1, "至少指出一项效度威胁"),
            min_items("ethics", 1, "至少说明一项伦理要求"),
        ],
        "limitations": [_LIMIT_METHOD, "方案不等于获批，实际执行需遵守机构伦理审查"],
        "examples": ["设计一个班级层面的教学干预实验", "为问卷研究写抽样与流程"],
    },
    "academic_writing": {
        "category": "writing",
        "description": "按学术规范组织论证：结构、论点、证据与引用位置",
        "when_to_use": "需要写论文提纲、章节或修改学术表达时",
        "trigger_conditions": ["学术写作", "论文", "写作", "提纲", "摘要", "论证结构"],
        "input_schema": {
            "type": "object",
            "properties": {
                "topic": {"type": "string", "description": "写作主题或章节任务"},
                "section": {"type": "string", "description": "引言、方法、结果或讨论"},
            },
            "required": ["topic"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "outline": {"type": "array", "items": {"type": "string"}},
                "claims": {"type": "array", "items": {"type": "string"}},
                "evidence_links": {"type": "array", "items": {"type": "string"}},
                "style_notes": {"type": "array", "items": {"type": "string"}},
                "checklist": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["outline", "claims", "evidence_links", "style_notes", "checklist"],
        },
        "steps": [
            "明确读者、章节功能与要回答的核心问题",
            "给出层级提纲：每节只承担一个论证任务",
            "把每个论点绑定到证据、数据或文献位置",
            "标注需要引用的地方与不能过度断言的表述",
            "按学术规范列出提交前检查清单",
        ],
        "checks": [
            "论点与证据是否一一对应",
            "是否区分事实陈述、解释与推测",
            "引用位置是否完整，避免无来源断言",
        ],
        "required_tools": [],
        "quality_rules": [
            min_items("outline", 2, "提纲至少包含两个层级或章节"),
            min_items("claims", 2, "至少列出两个核心论点"),
            min_items("evidence_links", 1, "至少为一个论点绑定证据来源"),
            min_items("style_notes", 1, "至少给出一条学术表达要求"),
            min_items("checklist", 2, "提交前检查清单至少两项"),
        ],
        "limitations": ["不替代具体期刊或学校的格式规范", "不生成未核实的文献引用"],
        "examples": ["写一篇课程论文的引言提纲", "修改讨论部分避免过度推断"],
    },
    "citation_management": {
        "category": "citation",
        "description": "核验并整理引用：区分已核实、不匹配与无法确认的文献",
        "when_to_use": "需要整理参考文献、核对 DOI 或统一引用格式时",
        "trigger_conditions": ["引用", "参考文献", "DOI", "文献格式", "citation"],
        "input_schema": {
            "type": "object",
            "properties": {
                "references": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "待核验的 DOI、标题或文献条目",
                },
            },
            "required": ["references"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "verified": {"type": "array", "items": {"type": "string"}},
                "unverified": {"type": "array", "items": {"type": "string"}},
                "mismatches": {"type": "array", "items": {"type": "string"}},
                "format_rule": {"type": "string"},
                "note": {"type": "string"},
            },
            "required": ["verified", "unverified", "mismatches", "format_rule", "note"],
        },
        "steps": [
            "逐条调用 citation_verification 核验 DOI 或标题",
            "把结果分为 verified、mismatch 与 not_found 三类",
            "对不匹配条目记录具体字段差异，不擅自改写原文",
            "说明采用的引用格式（APA、GB/T 7714 等）",
            "无法核实的文献标为待核实，禁止写成已证实",
        ],
        "checks": [
            "每条引用是否有真实核验结果",
            "mismatch 是否指出具体字段而非笼统否定",
            "是否避免把 not_found 当作文献不存在",
        ],
        "required_tools": ["citation_verification"],
        "quality_rules": [
            required("format_rule", "必须说明采用的引用格式"),
            required_any(
                ["verified", "unverified"], "至少给出一条核验结果（已核实或待核实）"
            ),
            min_length("note", 10, "必须说明核验边界与处理方式"),
        ],
        "limitations": ["只能核验数据库中的元数据，不能判断文献结论是否正确", "格式规范以目标期刊或学校要求为准"],
        "examples": ["整理一篇课程论文的参考文献并核验 DOI", "检查引用标题与年份是否匹配"],
    },
    "research_quality_review": {
        "category": "research_review",
        "description": "审查研究方案或论文的效度、证据强度与可复现性",
        "when_to_use": "需要评价一项研究是否可信、能否复现或结论是否过强时",
        "trigger_conditions": ["研究质量", "审查", "可复现", "效度", "研究评价", "同行评议"],
        "input_schema": {
            "type": "object",
            "properties": {
                "study": {"type": "string", "description": "待审查的研究方案或结论"},
            },
            "required": ["study"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "design_fit": {"type": "string"},
                "validity_issues": {"type": "array", "items": {"type": "string"}},
                "evidence_strength": {"type": "string"},
                "reproducibility": {"type": "array", "items": {"type": "string"}},
                "verdict": {"type": "string"},
                "fixes": {"type": "array", "items": {"type": "string"}},
            },
            "required": [
                "design_fit",
                "validity_issues",
                "evidence_strength",
                "reproducibility",
                "verdict",
                "fixes",
            ],
        },
        "steps": [
            "确认研究问题、方法与结论之间的对应关系",
            "检查内部效度：选择偏差、混淆变量、测量误差与流失",
            "评估外部效度：样本、情境与时间边界",
            "检查可复现性：数据、代码、流程与报告是否完整",
            "按证据强度给出分级判断与可执行修改建议",
        ],
        "checks": [
            "是否区分方法缺陷与结论表述过强",
            "是否给出可操作的修复建议",
            "证据强度判断是否与所列问题一致",
        ],
        "required_tools": [],
        "quality_rules": [
            min_length("design_fit", 10, "必须评价研究设计与问题的匹配度"),
            min_items("validity_issues", 2, "至少指出两个效度问题"),
            min_length("evidence_strength", 10, "必须给出证据强度判断"),
            min_items("reproducibility", 1, "至少检查一项可复现性条件"),
            required("verdict", "必须给出总体判断"),
            min_items("fixes", 2, "至少给出两条修改建议"),
        ],
        "limitations": ["只审查文本中呈现的信息，无法核实未报告的数据", "不替代正式同行评议"],
        "examples": ["审查一份准实验研究的效度", "判断论文结论是否超出证据"],
    },
}

_CHECKS: dict[str, list[str]] = {name: list(spec["checks"]) for name, spec in SKILLS.items()}


def run(skill, inputs: dict) -> SkillExecution:
    spec = SKILLS.get(skill.name)
    if spec is None:
        raise ValueError(f"研究方法模块不支持 Skill：{skill.name}")
    return build_execution(
        skill,
        inputs,
        list(spec["steps"]),
        list(_CHECKS[skill.name]),
    )


__all__ = ["SKILLS", "run"]
