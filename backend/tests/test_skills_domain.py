from __future__ import annotations

import asyncio

from app.agents.registry import registry
from app.skills.loader import skill_loader
from app.skills.planner import skill_planner
from app.skills.registry import skills_registry
from app.tools.base import ToolContext
from app.tools.permissions import tool_permission_manager
from app.tools.registry import tool_registry

ECON_SKILLS = {
    "alex": {
        "microeconomics_analysis",
        "macroeconomics_analysis",
        "econometric_analysis",
        "cost_benefit_analysis",
        "digital_economy_analysis",
        "platform_economy_analysis",
    },
    # Mia 是跨学科 AI 助教，不加载任何特定专业的 Skill 包
    "mia": set(),
    "ethan": {
        "microeconomics_analysis",
        "digital_economy_analysis",
        "platform_economy_analysis",
    },
}

AI_SKILLS = {
    "alex": {
        "ai_concept_analysis",
        "machine_learning_analysis",
        "llm_mechanism_explanation",
        "agent_architecture_analysis",
        "code_explanation",
    },
    "mia": {"ai_concept_analysis", "llm_mechanism_explanation"},
    "ethan": {
        "ai_concept_analysis",
        "machine_learning_analysis",
        "llm_mechanism_explanation",
        "agent_architecture_analysis",
        "code_explanation",
    },
}

DATA_SKILLS = {
    "alex": {
        "data_cleaning",
        "exploratory_data_analysis",
        "statistical_analysis",
        "regression_analysis",
        "data_interpretation",
    },
    "mia": set(),
    "ethan": {
        "data_cleaning",
        "exploratory_data_analysis",
        "statistical_analysis",
        "regression_analysis",
        "data_interpretation",
    },
}

VALID_ECONOMETRIC_RESULT = {
    "model_spec": "wage = a + b*education + e，使用一元 OLS 估计",
    "assumptions": ["教育与误差项不相关", "线性关系成立"],
    "results": "statistics regression 返回真实系数与 R²",
    "interpretation": "教育年限每增加一年，样本内工资平均同向变化，但仅能解释相关关系",
    "caveats": ["遗漏能力变量会导致估计偏误"],
    "conclusion": "在识别假设成立时可作相关推断，不能直接解释为因果回报",
}


def _loaded() -> None:
    registry.load()
    skills_registry.load()


def test_economics_pack_is_scoped_per_agent() -> None:
    _loaded()
    for agent_id, expected in ECON_SKILLS.items():
        names = {skill.name for skill in skills_registry.for_agent(agent_id)}
        assert expected <= names
    assert "econometric_analysis" not in {
        skill.name for skill in skills_registry.for_agent("mia")
    }
    assert "microeconomics_analysis" not in {
        skill.name for skill in skills_registry.for_agent("mia")
    }
    mia_skills = {skill.name for skill in skills_registry.for_agent("mia")}
    assert "digital_economy_analysis" not in mia_skills
    assert "platform_economy_analysis" not in mia_skills
    # 共享 Skill 合并授权，而不是重复注册；经济学 Skill 不再授权给 Mia
    micro = skills_registry.get("microeconomics_analysis")[0]
    assert set(micro.applicable_agents) == {"alex", "ethan"}
    digital = skills_registry.get("digital_economy_analysis")[0]
    assert set(digital.applicable_agents) == {"alex", "ethan"}


def test_economics_skill_has_domain_methodology() -> None:
    _loaded()
    loaded = skill_loader.load(registry.get("alex"), "microeconomics_analysis")
    joined = "".join(loaded.steps)
    assert "边际" in joined and "前提" in joined
    assert loaded.required_tools == []
    assert loaded.output_fields == [
        "framework",
        "premises",
        "analysis",
        "conditions",
        "empirical_note",
        "conclusion",
    ]
    assert any("理论推导" in rule.get("message", "") for rule in loaded.quality_rules)

    econometric = skill_loader.load(registry.get("alex"), "econometric_analysis")
    assert econometric.required_tools == ["statistics"]
    assert any("识别假设" in step for step in econometric.steps)


def test_planner_matches_economics_question() -> None:
    _loaded()
    plan = skill_planner.plan(
        registry.get("alex"), "请用计量方法检验教育年限对工资的影响，并说明内生性"
    )
    assert plan.should_use_skills is True
    names = {step.skill for step in plan.steps}
    assert "econometric_analysis" in names
    assert plan.required_tools == ["statistics"]


def test_use_skill_requires_real_tool_evidence() -> None:
    _loaded()
    profile = registry.get("alex")
    context = ToolContext(
        agent_id="alex",
        task_id="t-evidence",
        conversation_id="c-evidence",
    )
    tool = tool_permission_manager.tools_for(profile, context)["use_skill"]
    args = {
        "skill": "econometric_analysis",
        "input": {"question": "教育年限对工资的影响"},
        "result": VALID_ECONOMETRIC_RESULT,
    }

    without = asyncio.run(tool.handler(dict(args)))
    assert without["status"] == "incomplete"
    assert any(
        issue["kind"] == "tool_evidence"
        for issue in without["evaluation"]["issues"]
    )

    # 真实执行 statistics 工具，再记录成功证据
    stats_result = asyncio.run(
        tool_registry.get("statistics").handler(
            {
                "action": "regression",
                "x": [1, 2, 3, 4, 5],
                "y": [2.1, 3.9, 6.2, 7.8, 10.1],
            }
        )
    )
    assert stats_result["slope"] > 0
    context.record("statistics")

    with_evidence = asyncio.run(tool.handler(dict(args)))
    assert with_evidence["status"] == "passed"


def test_cost_benefit_requires_calculator_evidence() -> None:
    _loaded()
    profile = registry.get("alex")
    context = ToolContext(agent_id="alex", task_id="t-cba", conversation_id="c-cba")
    tool = tool_permission_manager.tools_for(profile, context)["use_skill"]
    result = {
        "scope": "三年期信息化项目，折现率 8%",
        "cost_items": ["一次性投入 100 万"],
        "benefit_items": ["每年节省 45 万"],
        "metrics": "calculator 计算得到 NPV 与回收期",
        "decision_rule": "NPV>0 且回收期短于三年则采纳",
        "conclusion": "在给定折现率下项目可行，但收益实现存在不确定性",
    }
    args = {"skill": "cost_benefit_analysis", "input": {"project": "信息化"}, "result": result}
    assert asyncio.run(tool.handler(dict(args)))["status"] == "incomplete"

    assert asyncio.run(tool_registry.get("calculator").handler({"expression": "45*3-100"}))[
        "value"
    ] == 35
    context.record("calculator")
    passed = asyncio.run(tool.handler(dict(args)))
    assert passed["status"] == "passed"


def test_free_tool_skill_passes_without_evidence() -> None:
    _loaded()
    # 该用例校验评估器对无证据 Skill 的判定；改用持有该经济学 Skill 的 Alex，
    # Mia 已随角色重构移除专业 Skill 包。
    profile = registry.get("alex")
    tool = tool_permission_manager.tools_for(profile)["use_skill"]
    result = {
        "definition_scope": "讨论产业数字化，而非数字产业化",
        "mechanisms": ["降低交易成本", "提高供需匹配效率"],
        "evidence": ["待核实：行业数字化渗透率数据尚未取得"],
        "measurement_limits": ["免费数字服务未计入产出，可能低估贡献"],
        "conclusion": "数字化通过降低交易成本提升效率，但幅度依赖企业能力与互补投入",
    }
    response = asyncio.run(
        tool.handler(
            {
                "skill": "digital_economy_analysis",
                "input": {"question": "数字化如何影响中小企业"},
                "result": result,
            }
        )
    )
    assert response["status"] == "passed"


def test_evaluator_rejects_shallow_economics_result() -> None:
    _loaded()
    profile = registry.get("alex")
    context = ToolContext(agent_id="alex", task_id="t-shallow", conversation_id="c-shallow")
    context.record("calculator")
    tool = tool_permission_manager.tools_for(profile, context)["use_skill"]
    response = asyncio.run(
        tool.handler(
            {
                "skill": "cost_benefit_analysis",
                "input": {"project": "x"},
                "result": {
                    "scope": "太短",
                    "cost_items": [],
                    "benefit_items": [],
                    "metrics": "",
                    "decision_rule": "",
                    "conclusion": "",
                },
            }
        )
    )
    assert response["status"] == "failed"
    fields = {issue["field"] for issue in response["evaluation"]["issues"]}
    assert {"scope", "cost_items", "benefit_items", "metrics"} <= fields


def test_ai_and_data_packs_are_scoped_per_agent() -> None:
    _loaded()
    for table in (AI_SKILLS, DATA_SKILLS):
        for agent_id, expected in table.items():
            names = {skill.name for skill in skills_registry.for_agent(agent_id)}
            assert expected <= names
    mia_skills = {skill.name for skill in skills_registry.for_agent("mia")}
    assert "machine_learning_analysis" not in mia_skills
    assert "data_cleaning" not in mia_skills


def test_ai_skill_is_mechanism_oriented() -> None:
    _loaded()
    llm = skill_loader.load(registry.get("alex"), "llm_mechanism_explanation")
    joined = "".join(llm.steps)
    assert "预训练" in joined and "注意力" in joined
    assert llm.required_tools == []
    assert "misconceptions" in llm.output_fields

    loader_output = skill_loader.load(registry.get("ethan"), "code_explanation")
    assert "复杂度" in "".join(loader_output.steps)
    assert any("边界" in check for check in loader_output.checks)


def test_exploratory_analysis_needs_real_statistics_evidence() -> None:
    _loaded()
    profile = registry.get("ethan")
    context = ToolContext(agent_id="ethan", task_id="t-eda", conversation_id="c-eda")
    tool = tool_permission_manager.tools_for(profile, context)["use_skill"]
    result = {
        "overview": "样本 8 条，单变量连续数据，观察单位为订单",
        "descriptive_stats": "statistics describe 返回真实均值与分位数",
        "patterns": ["分布右偏，存在少量高值订单"],
        "anomalies": ["最大值为中位数的三倍以上，需要核对录入"],
        "next_steps": ["对高值订单单独建模或做稳健性检验"],
    }
    args = {"skill": "exploratory_data_analysis", "input": {"question": "订单金额分布"}, "result": result}
    assert asyncio.run(tool.handler(dict(args)))["status"] == "incomplete"

    described = asyncio.run(
        tool_registry.get("statistics").handler(
            {"action": "describe", "data": [2, 4, 4, 4, 5, 5, 7, 9]}
        )
    )
    assert described["mean"] == 5
    context.record("statistics")
    assert asyncio.run(tool.handler(dict(args)))["status"] == "passed"


def test_data_cleaning_requires_python_execution() -> None:
    _loaded()
    profile = registry.get("alex")
    context = ToolContext(agent_id="alex", task_id="t-clean", conversation_id="c-clean")
    tool = tool_permission_manager.tools_for(profile, context)["use_skill"]
    result = {
        "issues_found": ["缺失率 8%，且集中在收入字段"],
        "cleaning_steps": ["按组中位数填补缺失", "删除完全重复的订单记录"],
        "verification": "python_sandbox 执行后报告清洗前后记录数",
        "impact": "填补会缩小方差，敏感性分析需要保留删除缺失的版本",
        "conclusion": "清洗后可用于描述分析，但需报告填补规则",
    }
    args = {"skill": "data_cleaning", "input": {"data_description": "订单表"}, "result": result}
    assert asyncio.run(tool.handler(dict(args)))["status"] == "incomplete"

    executed = asyncio.run(tool_registry.get("python_sandbox").handler({"code": "print(12-1)"}))
    assert executed["output"].strip() == "11"
    context.record("python_sandbox")
    assert asyncio.run(tool.handler(dict(args)))["status"] == "passed"


def test_agent_differentiation_is_reflected_in_prompt() -> None:
    _loaded()
    alex = registry.get("alex")
    mia = registry.get("mia")
    ethan = registry.get("ethan")

    assert "econometric_analysis" in alex.behavior.preferred_skills
    assert "cost_benefit_analysis" in alex.behavior.preferred_skills
    assert "critical_questioning" in ethan.behavior.preferred_skills
    assert "data_interpretation" in ethan.behavior.preferred_skills
    assert "llm_mechanism_explanation" in mia.behavior.preferred_skills

    assert "econometric_analysis" in alex.system_prompt
    assert "machine_learning_analysis" in alex.system_prompt
    assert "machine_learning_analysis" not in mia.system_prompt
    assert "data_cleaning" not in mia.system_prompt
    assert "microeconomics_analysis" in ethan.system_prompt


