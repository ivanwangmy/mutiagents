"""经济学与数字经济 Skill（P4 第一批）。

每个 Skill 独立声明输入契约、执行流程、检查点、所需工具、输出契约与
质量规则；Handler 只负责把方法与契约原样交给模型，真实分析由模型结合
Tool 证据完成，结果由 evaluator 做机器校验。
"""

from __future__ import annotations

from app.skills.base import SkillExecution, build_execution
from app.skills.quality import min_items, min_length, required

_LIMIT_THEORY = "只提供分析框架与检查点，不替代数据库、统计年鉴或企业财报"
_LIMIT_EVIDENCE = "未取得真实数据时必须标注为理论推导或假设，不能写成经验事实"

SKILLS: dict[str, dict] = {
    "microeconomics_analysis": {
        "category": "economics",
        "description": "用微观经济学框架分析个体决策、市场均衡与福利变化，明确前提与适用边界",
        "when_to_use": "问题涉及价格、供需、消费者或厂商决策、市场效率时",
        "trigger_conditions": ["价格", "供需", "边际", "消费者", "厂商", "市场均衡", "福利"],
        "input_schema": {
            "type": "object",
            "properties": {
                "question": {"type": "string", "description": "要分析的微观经济学问题"},
                "market": {"type": "string", "description": "涉及的市场或主体"},
            },
            "required": ["question"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "framework": {"type": "string"},
                "premises": {"type": "array", "items": {"type": "string"}},
                "analysis": {"type": "array", "items": {"type": "string"}},
                "conditions": {"type": "array", "items": {"type": "string"}},
                "empirical_note": {"type": "string"},
                "conclusion": {"type": "string"},
            },
            "required": [
                "framework",
                "premises",
                "analysis",
                "conditions",
                "empirical_note",
                "conclusion",
            ],
        },
        "steps": [
            "确定分析对象（消费者、厂商或市场）与决策时间尺度",
            "选择框架（边际分析、供需均衡、弹性、福利分析）并写出前提假设",
            "逐条推导：外生变化 → 边际激励 → 数量/价格调整 → 福利结果",
            "标明理论推导依赖的条件，以及现实中可能失效的原因",
            "区分模型结论与经验证据，数据不足时明确标注",
        ],
        "checks": [
            "前提假设是否显式写出，而不是默认成立",
            "是否区分了模型推导与真实市场观察",
            "是否说明了结论成立的市场结构与时间条件",
        ],
        "required_tools": [],
        "quality_rules": [
            min_length("framework", 8, "必须说明使用的微观理论框架"),
            min_items("premises", 1, "至少写出一条前提假设"),
            min_items("analysis", 2, "推理链至少包含两个推导步骤"),
            min_items("conditions", 1, "至少说明一条结论成立条件"),
            min_length("empirical_note", 15, "必须区分理论推导与现实经验证据"),
            required("conclusion", "必须给出有条件的结论"),
        ],
        "limitations": [_LIMIT_THEORY, _LIMIT_EVIDENCE],
        "examples": ["分析最低工资上调对低技能就业的影响", "用边际效用解释为什么需求曲线向下倾斜"],
    },
    "macroeconomics_analysis": {
        "category": "economics",
        "description": "用宏观框架分析增长、通胀、就业与政策传导，区分短期波动与长期趋势",
        "when_to_use": "问题涉及 GDP、通胀、失业、货币政策、财政政策或经济周期时",
        "trigger_conditions": ["GDP", "通胀", "失业", "货币政策", "财政政策", "经济周期", "增长"],
        "input_schema": {
            "type": "object",
            "properties": {
                "question": {"type": "string"},
                "region": {"type": "string", "description": "经济体或地区"},
            },
            "required": ["question"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "framework": {"type": "string"},
                "indicators": {"type": "array", "items": {"type": "string"}},
                "transmission": {"type": "array", "items": {"type": "string"}},
                "tradeoffs": {"type": "array", "items": {"type": "string"}},
                "data_note": {"type": "string"},
                "conclusion": {"type": "string"},
            },
            "required": [
                "framework",
                "indicators",
                "transmission",
                "tradeoffs",
                "data_note",
                "conclusion",
            ],
        },
        "steps": [
            "界定经济体、时间范围与要解释的宏观变量",
            "选择框架（总需求-总供给、IS-LM、增长核算、菲利普斯曲线）",
            "列出关键指标及其口径，避免把不同口径的数据混用",
            "推导政策或冲击的传导链：工具 → 中间变量 → 目标变量",
            "写清政策取舍与副作用，并区分短期与长期影响",
        ],
        "checks": [
            "指标口径是否明确且彼此可比",
            "传导链是否完整，是否跳过中间机制",
            "是否把相关性表述为因果",
        ],
        "required_tools": [],
        "quality_rules": [
            min_length("framework", 8, "必须说明使用的宏观分析框架"),
            min_items("indicators", 1, "至少列出一个关键宏观指标及其口径"),
            min_items("transmission", 2, "传导链至少包含两个环节"),
            min_items("tradeoffs", 1, "至少说明一项政策取舍或副作用"),
            min_length("data_note", 15, "必须说明数据来源或标注为理论推演"),
            required("conclusion", "必须给出有条件的结论"),
        ],
        "limitations": [_LIMIT_THEORY, _LIMIT_EVIDENCE],
        "examples": ["分析加息对通胀与就业的时滞影响", "解释潜在增长率与实际增长率的差异"],
    },
    "econometric_analysis": {
        "category": "economics",
        "description": "设计并解释计量回归：明确模型设定、识别假设、估计结果与因果边界",
        "when_to_use": "需要从数据估计关系、检验假设或解释回归结果时",
        "trigger_conditions": ["回归", "计量", "显著性", "系数", "内生性", "工具变量", "面板数据"],
        "input_schema": {
            "type": "object",
            "properties": {
                "question": {"type": "string"},
                "x": {"type": "array", "items": {"type": "number"}, "description": "自变量样本"},
                "y": {"type": "array", "items": {"type": "number"}, "description": "因变量样本"},
                "method": {"type": "string", "description": "OLS、IV、DID 等"},
            },
            "required": ["question"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "model_spec": {"type": "string"},
                "assumptions": {"type": "array", "items": {"type": "string"}},
                "results": {"type": "string"},
                "interpretation": {"type": "string"},
                "caveats": {"type": "array", "items": {"type": "string"}},
                "conclusion": {"type": "string"},
            },
            "required": [
                "model_spec",
                "assumptions",
                "results",
                "interpretation",
                "caveats",
                "conclusion",
            ],
        },
        "steps": [
            "写出被解释变量、解释变量与模型形式",
            "列出识别假设（外生性、线性、同方差等）并说明为何可能不成立",
            "有真实数据时调用 statistics 的 regression/correlation 获取系数、R² 与样本量",
            "按经济含义解释系数大小，而不是只报显著性",
            "说明内生性、遗漏变量与样本选择对因果解释的限制",
        ],
        "checks": [
            "回归结果是否来自真实工具调用，而不是编造系数",
            "是否区分统计显著与经济显著",
            "是否说明因果解释所需的识别条件",
        ],
        "required_tools": ["statistics"],
        "quality_rules": [
            min_length("model_spec", 10, "必须写出可估计的模型设定"),
            min_items("assumptions", 2, "至少列出两条识别假设"),
            required("results", "必须报告真实估计结果或明确说明数据不足"),
            min_length("interpretation", 15, "必须按经济含义解释系数"),
            min_items("caveats", 1, "至少说明一条识别或推断限制"),
            required("conclusion", "必须给出有边界的结论"),
        ],
        "limitations": [_LIMIT_THEORY, "统计显著不等于因果成立；工具只能给出相关与拟合信息"],
        "examples": ["用一元回归估计教育年限对收入的影响并讨论内生性", "解释 DID 设计的前提"],
    },
    "cost_benefit_analysis": {
        "category": "economics",
        "description": "对项目或政策做成本收益分解、折现与决策规则判断",
        "when_to_use": "需要在多个方案间比较投入产出、计算净现值或回收期时",
        "trigger_conditions": ["成本", "收益", "净现值", "NPV", "回收期", "投资", "政策评估"],
        "input_schema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "costs": {"type": "array", "items": {"type": "number"}},
                "benefits": {"type": "array", "items": {"type": "number"}},
                "discount_rate": {"type": "number"},
                "horizon_years": {"type": "integer"},
            },
            "required": ["project"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "scope": {"type": "string"},
                "cost_items": {"type": "array", "items": {"type": "string"}},
                "benefit_items": {"type": "array", "items": {"type": "string"}},
                "metrics": {"type": "string"},
                "decision_rule": {"type": "string"},
                "conclusion": {"type": "string"},
            },
            "required": [
                "scope",
                "cost_items",
                "benefit_items",
                "metrics",
                "decision_rule",
                "conclusion",
            ],
        },
        "steps": [
            "界定评估范围、时间跨度与折现率",
            "分别列出可货币化的成本与收益，标注不可货币化项",
            "用 calculator 计算净现值、收益成本比或回收期，禁止手算冒充",
            "说明决策规则（NPV>0、BCR>1 等）与敏感性来源",
            "给出结论并列出关键不确定性",
        ],
        "checks": [
            "成本与收益是否存在重复计算或遗漏",
            "折现率与时间跨度是否说明依据",
            "计算是否来自工具而不是估算",
        ],
        "required_tools": ["calculator"],
        "quality_rules": [
            min_length("scope", 10, "必须界定评估范围与时间跨度"),
            min_items("cost_items", 1, "至少列出一项成本"),
            min_items("benefit_items", 1, "至少列出一项收益"),
            required("metrics", "必须给出真实计算指标"),
            min_length("decision_rule", 10, "必须说明采用的决策规则"),
            required("conclusion", "必须给出明确结论与不确定性"),
        ],
        "limitations": [_LIMIT_THEORY, "不可货币化的社会与环境影响只能定性说明"],
        "examples": ["比较两个信息化项目的净现值", "评估一项补贴政策的成本收益"],
    },
    "digital_economy_analysis": {
        "category": "economics",
        "description": "分析数字技术对生产、交易与分配的影响，区分机制、证据与测量局限",
        "when_to_use": "问题涉及数字化转型、数据要素、数字鸿沟或数字化生产率时",
        "trigger_conditions": ["数字经济", "数字化", "数据要素", "数字鸿沟", "数字化转型", "生产率"],
        "input_schema": {
            "type": "object",
            "properties": {
                "question": {"type": "string"},
                "phenomenon": {"type": "string", "description": "具体现象或案例"},
            },
            "required": ["question"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "definition_scope": {"type": "string"},
                "mechanisms": {"type": "array", "items": {"type": "string"}},
                "evidence": {"type": "array", "items": {"type": "string"}},
                "measurement_limits": {"type": "array", "items": {"type": "string"}},
                "conclusion": {"type": "string"},
            },
            "required": [
                "definition_scope",
                "mechanisms",
                "evidence",
                "measurement_limits",
                "conclusion",
            ],
        },
        "steps": [
            "界定讨论的是数字产业化、产业数字化还是数据要素本身",
            "列出作用机制：降低交易成本、匹配效率、规模经济、数据反馈",
            "区分已有证据、待核实数据与纯粹推断",
            "说明数字经济的统计口径与测量困难（免费服务、质量变化等）",
            "给出有条件结论，避免把趋势描述当作因果结论",
        ],
        "checks": [
            "概念口径是否前后一致",
            "证据是否标注来源或明确为假设",
            "是否把数字化等同于必然增长",
        ],
        "required_tools": [],
        "quality_rules": [
            min_length("definition_scope", 10, "必须界定数字经济的分析口径"),
            min_items("mechanisms", 2, "至少给出两条作用机制"),
            min_items("evidence", 1, "至少给出一条证据或明确标注为待核实"),
            min_items("measurement_limits", 1, "至少说明一条测量局限"),
            required("conclusion", "必须给出有条件的结论"),
        ],
        "limitations": [_LIMIT_THEORY, "数字经济统计口径差异大，跨来源数据不可直接比较"],
        "examples": ["分析数据要素为何具有非竞争性", "讨论数字化对中小企业生产率的影响"],
    },
    "platform_economy_analysis": {
        "category": "economics",
        "description": "分析平台的双边结构、定价、网络效应与治理风险",
        "when_to_use": "问题涉及平台企业、双边市场、补贴策略、锁定效应或平台监管时",
        "trigger_conditions": ["平台", "双边市场", "网络效应", "补贴", "抽成", "锁定", "平台监管"],
        "input_schema": {
            "type": "object",
            "properties": {
                "platform": {"type": "string"},
                "question": {"type": "string"},
            },
            "required": ["platform", "question"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "two_sided_structure": {"type": "string"},
                "pricing_logic": {"type": "array", "items": {"type": "string"}},
                "network_effects": {"type": "array", "items": {"type": "string"}},
                "governance_risks": {"type": "array", "items": {"type": "string"}},
                "conclusion": {"type": "string"},
            },
            "required": [
                "two_sided_structure",
                "pricing_logic",
                "network_effects",
                "governance_risks",
                "conclusion",
            ],
        },
        "steps": [
            "识别平台连接的两侧用户及各自的需求",
            "分析倾斜定价与补贴：哪一侧更价格敏感、哪一侧带来交叉网络效应",
            "区分同侧与交叉网络效应，并说明临界规模",
            "识别锁定、排他与数据集中带来的治理风险",
            "给出结论，并标明依赖的市场条件",
        ],
        "checks": [
            "是否混淆同侧网络效应与交叉网络效应",
            "是否把平台补贴简单解释为低价竞争",
            "是否说明结论依赖的市场结构",
        ],
        "required_tools": [],
        "quality_rules": [
            min_length("two_sided_structure", 10, "必须说明平台两侧用户结构"),
            min_items("pricing_logic", 1, "至少给出一条定价或补贴逻辑"),
            min_items("network_effects", 2, "至少区分两类网络效应"),
            min_items("governance_risks", 1, "至少指出一项治理风险"),
            required("conclusion", "必须给出有条件的结论"),
        ],
        "limitations": [_LIMIT_THEORY, "平台数据多不公开，实证判断需标注证据来源"],
        "examples": ["分析外卖平台为何补贴消费者而非商家", "讨论平台二选一的福利影响"],
    },
}

_CHECKS: dict[str, list[str]] = {name: list(spec["checks"]) for name, spec in SKILLS.items()}


def run(skill, inputs: dict) -> SkillExecution:
    spec = SKILLS.get(skill.name)
    if spec is None:
        raise ValueError(f"经济学模块不支持 Skill：{skill.name}")
    return build_execution(
        skill,
        inputs,
        list(spec["steps"]),
        list(_CHECKS[skill.name]),
    )


__all__ = ["SKILLS", "run"]
