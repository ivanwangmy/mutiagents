"""人工智能与计算机 Skill（P4 第二批）。

强调机制解释与适用边界：区分概念、算法、系统与工程实现，不把演示
效果当成普遍结论；涉及运行结果时必须来自真实工具。
"""

from __future__ import annotations

from app.skills.base import SkillExecution, build_execution
from app.skills.quality import min_items, min_length, required

_LIMIT = "只提供机制分析与检查点，不替代论文原文、官方文档或真实实验结果"
_LIMIT_EVIDENCE = "未运行实验或未取得数据时，必须标注为机制推断而非实测结论"

SKILLS: dict[str, dict] = {
    "ai_concept_analysis": {
        "category": "ai",
        "description": "辨析人工智能相关概念的层级、边界与常见误用",
        "when_to_use": "问题涉及 AI、AGI、机器学习、生成式模型等概念混淆时",
        "trigger_conditions": ["人工智能", "AI", "AGI", "生成式", "机器学习", "概念", "区别"],
        "input_schema": {
            "type": "object",
            "properties": {
                "concept": {"type": "string"},
                "context": {"type": "string"},
            },
            "required": ["concept"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "definition": {"type": "string"},
                "layer": {"type": "string"},
                "boundaries": {"type": "array", "items": {"type": "string"}},
                "confusions": {"type": "array", "items": {"type": "string"}},
                "example": {"type": "string"},
            },
            "required": ["definition", "layer", "boundaries", "confusions", "example"],
        },
        "steps": [
            "指出该概念所属层级：学科目标、技术范式、模型家族还是具体产品",
            "给出可检验的定义，并说明与相邻概念的分界",
            "列举常见误用：把能力演示等同于通用能力、把工具调用等同于理解",
            "给出一个正例与一个反例",
        ],
        "checks": [
            "是否区分了能力、方法与产品",
            "定义是否可检验而非营销话术",
            "是否说明了概念的历史与适用边界",
        ],
        "required_tools": [],
        "quality_rules": [
            min_length("definition", 10, "定义需要具体到可检验"),
            required("layer", "必须说明概念所属层级"),
            min_items("boundaries", 1, "至少说明一条适用边界"),
            min_items("confusions", 1, "至少辨析一个易混概念"),
            required("example", "必须给出具体例子"),
        ],
        "limitations": [_LIMIT, "概念边界随研究进展变化，需要标注时间背景"],
        "examples": ["辨析机器学习与深度学习的包含关系", "解释生成式 AI 与判别式模型的差异"],
    },
    "machine_learning_analysis": {
        "category": "ai",
        "description": "分析机器学习任务、数据、模型与评估之间的匹配关系",
        "when_to_use": "需要判断某个机器学习方案是否合理、指标是否可信时",
        "trigger_conditions": ["机器学习", "训练", "特征", "过拟合", "评估指标", "数据集", "泛化"],
        "input_schema": {
            "type": "object",
            "properties": {
                "question": {"type": "string"},
                "task": {"type": "string", "description": "分类、回归、聚类等"},
            },
            "required": ["question"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "task_setup": {"type": "string"},
                "data_requirements": {"type": "array", "items": {"type": "string"}},
                "model_choice": {"type": "string"},
                "evaluation": {"type": "array", "items": {"type": "string"}},
                "risks": {"type": "array", "items": {"type": "string"}},
                "conclusion": {"type": "string"},
            },
            "required": [
                "task_setup",
                "data_requirements",
                "model_choice",
                "evaluation",
                "risks",
                "conclusion",
            ],
        },
        "steps": [
            "明确任务类型、预测目标与决策用途",
            "检查数据条件：样本量、标签质量、分布偏移与泄漏风险",
            "选择与任务匹配的模型复杂度，说明取舍",
            "设计与业务目标一致的评估指标，区分离线与线上",
            "列出过拟合、数据泄漏与公平性等风险",
        ],
        "checks": [
            "评估指标是否与真实目标一致",
            "是否检查了数据泄漏与分布偏移",
            "是否把离线指标当作线上效果",
        ],
        "required_tools": [],
        "quality_rules": [
            min_length("task_setup", 10, "必须明确任务与预测目标"),
            min_items("data_requirements", 1, "至少列出一条数据要求"),
            min_length("model_choice", 8, "必须说明模型选择理由"),
            min_items("evaluation", 2, "至少给出两个评估维度"),
            min_items("risks", 1, "至少指出一项风险"),
            required("conclusion", "必须给出有条件的结论"),
        ],
        "limitations": [_LIMIT, _LIMIT_EVIDENCE],
        "examples": ["判断信用评分模型的评估指标是否合理", "分析小样本下深度模型的风险"],
    },
    "llm_mechanism_explanation": {
        "category": "ai",
        "description": "解释大语言模型的训练、推理与局限，区分机制与拟人化描述",
        "when_to_use": "问题涉及大模型原理、幻觉、上下文、微调或对齐时",
        "trigger_conditions": ["大模型", "LLM", "Transformer", "注意力", "幻觉", "微调", "对齐", "上下文"],
        "input_schema": {
            "type": "object",
            "properties": {
                "question": {"type": "string"},
                "aspect": {"type": "string", "description": "训练、推理、对齐等"},
            },
            "required": ["question"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "mechanism": {"type": "string"},
                "pipeline": {"type": "array", "items": {"type": "string"}},
                "limitations": {"type": "array", "items": {"type": "string"}},
                "misconceptions": {"type": "array", "items": {"type": "string"}},
                "conclusion": {"type": "string"},
            },
            "required": [
                "mechanism",
                "pipeline",
                "limitations",
                "misconceptions",
                "conclusion",
            ],
        },
        "steps": [
            "确定讨论的是预训练、微调、推理还是对齐阶段",
            "用 token 预测与注意力机制解释基本工作方式",
            "说明幻觉、上下文长度、知识截止等能力边界的来源",
            "纠正拟人化误读：模型没有稳定信念与意图",
            "给出结论并标注仍属开放研究的问题",
        ],
        "checks": [
            "是否把生成流畅等同于事实正确",
            "是否区分机制解释与产品行为描述",
            "是否说明结论的证据层级",
        ],
        "required_tools": [],
        "quality_rules": [
            min_length("mechanism", 15, "必须解释关键机制而非只给结论"),
            min_items("pipeline", 2, "至少描述两个处理阶段"),
            min_items("limitations", 1, "至少说明一项能力局限"),
            min_items("misconceptions", 1, "至少纠正一个常见误解"),
            required("conclusion", "必须给出有条件的结论"),
        ],
        "limitations": [_LIMIT, "模型内部机制仍有争议，需区分已验证结论与假设"],
        "examples": ["解释大模型为何会产生幻觉", "说明上下文窗口与检索增强的区别"],
    },
    "agent_architecture_analysis": {
        "category": "ai",
        "description": "分析智能体系统的规划、工具、记忆与协作架构及其失败模式",
        "when_to_use": "需要设计或评估 Agent 系统、工具调用链或多智能体协作时",
        "trigger_conditions": ["智能体", "Agent", "工具调用", "规划", "记忆", "多智能体", "工作流"],
        "input_schema": {
            "type": "object",
            "properties": {
                "question": {"type": "string"},
                "architecture": {"type": "string"},
            },
            "required": ["question"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "components": {"type": "array", "items": {"type": "string"}},
                "control_flow": {"type": "array", "items": {"type": "string"}},
                "failure_modes": {"type": "array", "items": {"type": "string"}},
                "evaluation": {"type": "array", "items": {"type": "string"}},
                "conclusion": {"type": "string"},
            },
            "required": [
                "components",
                "control_flow",
                "failure_modes",
                "evaluation",
                "conclusion",
            ],
        },
        "steps": [
            "拆出架构组件：模型、工具、记忆、规划器、执行器与评审",
            "说明控制流：谁决定下一步、何时停止、如何回填工具结果",
            "识别失败模式：循环、越权、工具误用、上下文污染",
            "给出可观测与可验证的评估指标",
            "说明何时不应使用 Agent，而应直接调用固定流程",
        ],
        "checks": [
            "是否说明终止条件与预算约束",
            "是否区分规划与执行职责",
            "是否给出真实可测的评估方式",
        ],
        "required_tools": [],
        "quality_rules": [
            min_items("components", 2, "至少拆出两个架构组件"),
            min_items("control_flow", 2, "至少描述两个控制环节"),
            min_items("failure_modes", 1, "至少指出一种失败模式"),
            min_items("evaluation", 1, "至少给出一项评估指标"),
            required("conclusion", "必须给出适用性结论"),
        ],
        "limitations": [_LIMIT, "不同框架实现差异大，结论需绑定具体架构"],
        "examples": ["分析工具调用循环的终止条件", "比较多智能体辩论与单 Agent 的取舍"],
    },
    "code_explanation": {
        "category": "ai",
        "description": "逐层解释代码意图、数据流与边界条件，避免逐行翻译",
        "when_to_use": "需要讲清一段代码做什么、为什么这样写、哪里可能出错时",
        "trigger_conditions": ["代码", "函数", "报错", "实现", "逻辑", "解释这段"],
        "input_schema": {
            "type": "object",
            "properties": {
                "code": {"type": "string"},
                "language": {"type": "string"},
                "question": {"type": "string"},
            },
            "required": ["code"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "purpose": {"type": "string"},
                "data_flow": {"type": "array", "items": {"type": "string"}},
                "edge_cases": {"type": "array", "items": {"type": "string"}},
                "complexity": {"type": "string"},
                "summary": {"type": "string"},
            },
            "required": ["purpose", "data_flow", "edge_cases", "complexity", "summary"],
        },
        "steps": [
            "先用一句话说明代码目标与调用场景",
            "按数据流而非行号讲解关键步骤",
            "标出边界条件、异常路径与隐含假设",
            "说明时间/空间复杂度或性能瓶颈",
            "给出可验证的输入输出例子",
        ],
        "checks": [
            "是否解释了意图而不是逐行翻译",
            "是否指出可能的边界错误",
            "是否避免编造未出现的函数或行为",
        ],
        "required_tools": [],
        "quality_rules": [
            min_length("purpose", 8, "必须说明代码目标"),
            min_items("data_flow", 2, "至少描述两个关键数据流步骤"),
            min_items("edge_cases", 1, "至少指出一个边界或异常情况"),
            min_length("complexity", 4, "必须说明复杂度或性能特征"),
            required("summary", "必须给出整体总结"),
        ],
        "limitations": [_LIMIT, "静态解释不能替代真实运行；行为不确定时应实际执行验证"],
        "examples": ["解释一段带缓存的递归函数", "说明异步代码的执行顺序"],
    },
}

_CHECKS: dict[str, list[str]] = {name: list(spec["checks"]) for name, spec in SKILLS.items()}


def run(skill, inputs: dict) -> SkillExecution:
    spec = SKILLS.get(skill.name)
    if spec is None:
        raise ValueError(f"人工智能模块不支持 Skill：{skill.name}")
    return build_execution(
        skill,
        inputs,
        list(spec["steps"]),
        list(_CHECKS[skill.name]),
    )


__all__ = ["SKILLS", "run"]
