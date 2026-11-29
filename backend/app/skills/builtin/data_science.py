"""数据科学 Skill（P4 第三批）。

所有定量结论必须来自真实统计/Python 工具输出；解释与因果判断分开。
"""

from __future__ import annotations

from app.skills.base import SkillExecution, build_execution
from app.skills.quality import min_items, min_length, required

_LIMIT = "只能基于真实数据与工具输出，不替代完整的数据治理或实验设计"
_LIMIT_EVIDENCE = "数据未提供时，只能给出方案与检查点，不能编造统计量"

SKILLS: dict[str, dict] = {
    "data_cleaning": {
        "category": "data",
        "description": "识别缺失、异常、重复与类型问题，并用真实代码验证清洗结果",
        "when_to_use": "数据质量影响分析结论、需要清洗或校验时",
        "trigger_conditions": ["缺失值", "异常值", "重复", "数据清洗", "数据类型", "数据质量"],
        "input_schema": {
            "type": "object",
            "properties": {
                "data_description": {"type": "string"},
                "issues": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["data_description"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "issues_found": {"type": "array", "items": {"type": "string"}},
                "cleaning_steps": {"type": "array", "items": {"type": "string"}},
                "verification": {"type": "string"},
                "impact": {"type": "string"},
                "conclusion": {"type": "string"},
            },
            "required": [
                "issues_found",
                "cleaning_steps",
                "verification",
                "impact",
                "conclusion",
            ],
        },
        "steps": [
            "先检查缺失比例、重复行、类型错误与异常值分布",
            "为每类问题选择处理方式，并说明为什么不是简单删除",
            "用 python_sandbox 真实执行清洗代码，报告清洗前后记录数与关键统计",
            "说明清洗对后续分析结论可能造成的偏差",
        ],
        "checks": [
            "是否区分缺失机制（随机缺失/非随机缺失）",
            "清洗结果是否有真实执行输出验证",
            "是否说明清洗带来的信息损失",
        ],
        "required_tools": ["python_sandbox"],
        "quality_rules": [
            min_items("issues_found", 1, "至少定位一类数据问题"),
            min_items("cleaning_steps", 2, "至少给出两个清洗步骤"),
            min_length("verification", 8, "必须说明如何验证清洗结果"),
            min_length("impact", 8, "必须说明对分析结论的影响"),
            required("conclusion", "必须给出结论"),
        ],
        "limitations": [_LIMIT, _LIMIT_EVIDENCE],
        "examples": ["处理含缺失与重复记录的销售数据", "识别异常值并说明处理理由"],
    },
    "exploratory_data_analysis": {
        "category": "data",
        "description": "用描述统计与分布特征探索数据，形成可检验的初步假设",
        "when_to_use": "刚拿到数据集、需要了解结构与异常模式时",
        "trigger_conditions": ["探索性", "描述统计", "分布", "均值", "中位数", "数据概览", "EDA"],
        "input_schema": {
            "type": "object",
            "properties": {
                "question": {"type": "string"},
                "data": {"type": "array", "items": {"type": "number"}},
                "variables": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["question"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "overview": {"type": "string"},
                "descriptive_stats": {"type": "string"},
                "patterns": {"type": "array", "items": {"type": "string"}},
                "anomalies": {"type": "array", "items": {"type": "string"}},
                "next_steps": {"type": "array", "items": {"type": "string"}},
            },
            "required": [
                "overview",
                "descriptive_stats",
                "patterns",
                "anomalies",
                "next_steps",
            ],
        },
        "steps": [
            "说明数据规模、变量类型与观察单位",
            "调用 statistics 的 describe 获取真实均值、分位数、离散程度",
            "描述分布形状与异常点，避免只看均值",
            "把观察转成可检验的假设，而不是直接下结论",
        ],
        "checks": [
            "统计量是否来自真实工具输出",
            "是否检查了异常值与分布偏斜",
            "是否把探索性相关当作因果",
        ],
        "required_tools": ["statistics"],
        "quality_rules": [
            min_length("overview", 10, "必须说明数据规模与变量类型"),
            required("descriptive_stats", "必须报告真实描述统计"),
            min_items("patterns", 1, "至少指出一个数据模式"),
            min_items("anomalies", 1, "至少指出一个异常或需注意点"),
            min_items("next_steps", 1, "至少给出一个后续检验方向"),
        ],
        "limitations": [_LIMIT, "探索性发现需要独立数据或正式检验确认"],
        "examples": ["对一组销售数据做分布概览", "发现收入数据的长尾特征"],
    },
    "statistical_analysis": {
        "category": "data",
        "description": "选择并执行统计检验，正确解释显著性、效应量与前提条件",
        "when_to_use": "需要比较组间差异或检验假设时",
        "trigger_conditions": ["显著性", "t检验", "假设检验", "p值", "效应量", "组间差异"],
        "input_schema": {
            "type": "object",
            "properties": {
                "question": {"type": "string"},
                "x": {"type": "array", "items": {"type": "number"}},
                "y": {"type": "array", "items": {"type": "number"}},
            },
            "required": ["question"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "hypotheses": {"type": "string"},
                "test_choice": {"type": "string"},
                "results": {"type": "string"},
                "interpretation": {"type": "string"},
                "caveats": {"type": "array", "items": {"type": "string"}},
            },
            "required": [
                "hypotheses",
                "test_choice",
                "results",
                "interpretation",
                "caveats",
            ],
        },
        "steps": [
            "写出原假设与备择假设，明确单侧或双侧",
            "根据数据类型与样本条件选择检验方法",
            "调用 statistics 的 ttest/correlation 获取真实统计量与 p 值",
            "解释 p 值不表示效应大小，补充效应量与置信区间",
            "说明多重比较、样本量与非独立性问题",
        ],
        "checks": [
            "假设是否与检验方法匹配",
            "是否区分统计显著与实际重要",
            "是否报告了真实工具结果",
        ],
        "required_tools": ["statistics"],
        "quality_rules": [
            min_length("hypotheses", 8, "必须写出可检验的假设"),
            min_length("test_choice", 8, "必须说明检验方法及理由"),
            required("results", "必须报告真实检验结果"),
            min_length("interpretation", 10, "必须解释结果的实际含义"),
            min_items("caveats", 1, "至少说明一条统计前提或限制"),
        ],
        "limitations": [_LIMIT, "检验只回答给定假设下的概率问题，不回答因果"],
        "examples": ["比较两种教学方法的成绩差异", "检验两个变量是否相关"],
    },
    "regression_analysis": {
        "category": "data",
        "description": "构建并解释回归模型，报告拟合、系数与模型假设检验",
        "when_to_use": "需要量化变量关系、控制混杂因素或做预测时",
        "trigger_conditions": ["回归", "系数", "R方", "拟合", "控制变量", "预测模型"],
        "input_schema": {
            "type": "object",
            "properties": {
                "question": {"type": "string"},
                "x": {"type": "array", "items": {"type": "number"}},
                "y": {"type": "array", "items": {"type": "number"}},
            },
            "required": ["question"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "model_form": {"type": "string"},
                "results": {"type": "string"},
                "coefficient_reading": {"type": "string"},
                "fit_quality": {"type": "string"},
                "limitations": {"type": "array", "items": {"type": "string"}},
            },
            "required": [
                "model_form",
                "results",
                "coefficient_reading",
                "fit_quality",
                "limitations",
            ],
        },
        "steps": [
            "写出回归方程与被解释变量、解释变量",
            "调用 statistics 的 regression 获取真实斜率、截距与 R²",
            "按单位解释系数，避免把相关解读为因果",
            "评估拟合质量与样本量，说明外推风险",
            "列出遗漏变量、非线性与异方差等限制",
        ],
        "checks": [
            "系数解释是否带单位",
            "是否用 R² 代替因果判断",
            "结果是否来自真实工具",
        ],
        "required_tools": ["statistics"],
        "quality_rules": [
            min_length("model_form", 6, "必须写出回归方程"),
            required("results", "必须报告真实估计结果"),
            min_length("coefficient_reading", 10, "必须按单位解释系数"),
            min_length("fit_quality", 6, "必须说明拟合质量"),
            min_items("limitations", 1, "至少说明一条模型限制"),
        ],
        "limitations": [_LIMIT, "线性回归不自动满足因果识别条件"],
        "examples": ["估计广告投入与销售额的关系", "解释 R² 为 0.9 是否代表模型可靠"],
    },
    "data_interpretation": {
        "category": "data",
        "description": "把统计结果转成有边界的业务/研究结论，区分事实、推断与建议",
        "when_to_use": "已有统计或模型结果、需要解释其含义与决策价值时",
        "trigger_conditions": ["结果解释", "结果解读", "业务含义", "结论", "显著性含义"],
        "input_schema": {
            "type": "object",
            "properties": {
                "question": {"type": "string"},
                "results": {"type": "string", "description": "已有统计结果摘要"},
            },
            "required": ["question"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "facts": {"type": "array", "items": {"type": "string"}},
                "inferences": {"type": "array", "items": {"type": "string"}},
                "uncertainties": {"type": "array", "items": {"type": "string"}},
                "recommendation": {"type": "string"},
                "conclusion": {"type": "string"},
            },
            "required": [
                "facts",
                "inferences",
                "uncertainties",
                "recommendation",
                "conclusion",
            ],
        },
        "steps": [
            "把工具输出中的数值事实与解释性判断分开列出",
            "说明推断依赖的额外假设与外部有效性边界",
            "指出样本、测量与时间范围带来的不确定性",
            "给出与证据强度匹配的建议，避免过度承诺",
        ],
        "checks": [
            "事实是否都能追溯到工具输出",
            "推断是否标注了假设",
            "建议是否超出证据支持范围",
        ],
        "required_tools": ["statistics"],
        "quality_rules": [
            min_items("facts", 1, "至少列出一条可追溯的事实"),
            min_items("inferences", 1, "至少给出一条推断并说明依据"),
            min_items("uncertainties", 1, "至少指出一项不确定性"),
            min_length("recommendation", 8, "建议必须具体且与证据匹配"),
            required("conclusion", "必须给出有边界的结论"),
        ],
        "limitations": [_LIMIT, "解释不能替代领域专家判断与决策责任"],
        "examples": ["解释相关性 0.6 的业务含义", "说明回归系数显著但效应很小的意义"],
    },
}

_CHECKS: dict[str, list[str]] = {name: list(spec["checks"]) for name, spec in SKILLS.items()}


def run(skill, inputs: dict) -> SkillExecution:
    spec = SKILLS.get(skill.name)
    if spec is None:
        raise ValueError(f"数据科学模块不支持 Skill：{skill.name}")
    return build_execution(
        skill,
        inputs,
        list(spec["steps"]),
        list(_CHECKS[skill.name]),
    )


__all__ = ["SKILLS", "run"]
