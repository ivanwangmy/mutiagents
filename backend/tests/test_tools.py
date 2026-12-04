from __future__ import annotations

import asyncio

import pytest

from app.agents.registry import registry
from app.skills.registry import (
    SkillInputError,
    SkillPermissionError,
    skills_registry,
)
from app.tools.base import ToolContext, ToolDefinition
from app.tools.builtin.academic_search import (
    academic_search,
    parse_arxiv_feed,
    parse_crossref_items,
)
from app.tools.builtin.calculator import calculate
from app.tools.builtin.citation_verification import (
    citation_verification,
    compare_claim,
    normalize_doi,
    title_similarity,
)
from app.tools.builtin.data_visualization import data_visualization
from app.tools.builtin.datetime_tool import datetime_tool
from app.tools.builtin.python_sandbox import SandboxValidationError, run_python
from app.tools.builtin.source_comparison import source_comparison
from app.tools.builtin.statistics_tool import statistics
from app.tools.builtin.unit_converter import unit_converter
from app.tools.builtin.web_common import WebAccessError, ensure_public_url
from app.tools.builtin.web_page_reader import parse_article, web_page_reader
from app.tools.builtin.web_search import (
    parse_arxiv_atom,
    parse_duckduckgo_html,
    parse_so360_html,
    web_search,
)
from app.tools.permissions import tool_permission_manager
from app.tools.registry import ToolRegistry, tool_registry


async def _noop(arguments: dict) -> dict:
    return {"ok": True}


def _tool(**overrides) -> ToolDefinition:
    data = {
        "name": "demo_tool",
        "description": "测试用工具",
        "parameters": {"type": "object", "properties": {}},
        "handler": _noop,
    }
    data.update(overrides)
    return ToolDefinition(**data)


def _profile(agent_id: str):
    registry.load()
    return registry.get(agent_id)


def test_tool_registry_has_real_tools() -> None:
    assert set(tool_registry.names()) == {
        "academic_search",
        "answer_quality_check",
        "calculator",
        "citation_verification",
        "course_profile_query",
        "course_relation_query",
        "data_visualization",
        "datetime",
        "document_export",
        "document_reader",
        "exercise_generate",
        "file_search",
        "knowledge_graph_query",
        "knowledge_retrieval",
        "learning_analytics_query",
        "learning_evidence_query",
        "learning_resource_query",
        "major_knowledge_search",
        "pdf_reader",
        "python_sandbox",
        "source_comparison",
        "spreadsheet_reader",
        "statistics",
        "text_file_reader",
        "unit_converter",
        "web_page_reader",
        "web_search",
    }
    schemas = tool_registry.to_openai_tools()
    assert all(schema["type"] == "function" for schema in schemas)
    assert {schema["function"]["name"] for schema in schemas} == set(tool_registry.names())


def test_calculator_evaluates_real_expression() -> None:
    result = asyncio.run(calculate({"expression": "(123*45+678)/3"}))
    assert result == {"expression": "(123*45+678)/3", "value": 2071}
    with pytest.raises(ValueError):
        asyncio.run(calculate({"expression": "__import__('os')"}))
    with pytest.raises(ValueError):
        asyncio.run(calculate({"expression": ""}))


def test_calculator_supports_percent_log_and_guards_huge_power() -> None:
    assert asyncio.run(calculate({"expression": "200*15%"}))["value"] == 30
    assert asyncio.run(calculate({"expression": "10%3"}))["value"] == 1
    assert asyncio.run(calculate({"expression": "log(8,2)"}))["value"] == 3
    with pytest.raises(ValueError):
        asyncio.run(calculate({"expression": "pow(2,99)"}))
    with pytest.raises(ValueError):
        asyncio.run(calculate({"expression": "factorial(5000)"}))


def test_calculator_verifies_expected_result() -> None:
    matched = asyncio.run(
        calculate(
            {"expression": "sqrt(2)", "expected": 1.41421356, "tolerance": 1e-6}
        )
    )
    assert matched["matched"] is True
    assert matched["difference"] < 1e-6

    mismatch = asyncio.run(calculate({"expression": "2+2", "expected": 5}))
    assert mismatch["matched"] is False
    assert mismatch["difference"] == 1

    with pytest.raises(ValueError):
        asyncio.run(calculate({"expression": "1+1", "expected": "2"}))
    with pytest.raises(ValueError):
        asyncio.run(calculate({"expression": "1+1", "expected": 2, "tolerance": 2}))


def test_datetime_add_and_format_actions() -> None:
    added = asyncio.run(
        datetime_tool(
            {
                "action": "add",
                "value": "2024-01-31T00:00:00Z",
                "amount": 1,
                "unit": "months",
            }
        )
    )
    assert added["iso"].startswith("2024-02-29")
    formatted = asyncio.run(
        datetime_tool(
            {
                "action": "format",
                "value": "2024-05-01T03:00:00Z",
                "timezone": "Asia/Shanghai",
                "pattern": "%Y年%m月%d日 %H:%M",
            }
        )
    )
    assert formatted["formatted"] == "2024年05月01日 11:00"
    with pytest.raises(ValueError):
        asyncio.run(
            datetime_tool(
                {"action": "add", "value": "2024-01-01T00:00:00Z", "amount": "x"}
            )
        )


def test_datetime_returns_real_clock_data() -> None:
    result = asyncio.run(datetime_tool({"action": "now", "timezone": "Asia/Shanghai"}))
    assert result["timezone"] == "Asia/Shanghai"
    assert len(result["date"]) == 10
    assert result["weekday"].startswith("周")
    assert result["timestamp"] > 1700000000


def test_python_sandbox_executes_in_subprocess() -> None:
    result = asyncio.run(run_python({"code": "print(sum(range(10)))\nprint(__name__)"}))
    assert result["output"].splitlines() == ["45", "__sandbox__"]
    assert result["memory_limit_mb"] == 256
    assert result["timeout_seconds"] == 5.0


def test_python_sandbox_returns_structured_execution_status() -> None:
    ok = asyncio.run(run_python({"code": "print('hi')"}))
    assert ok["status"] == "success"
    assert ok["output"].strip() == "hi"
    assert ok["stderr"] == ""

    failed = asyncio.run(
        run_python({"code": "print('before')\nraise ValueError('boom')"})
    )
    assert failed["status"] == "error"
    assert "boom" in (failed["error"] or "")
    assert "before" in failed["output"]


def test_python_sandbox_blocks_os_and_file_access() -> None:
    with pytest.raises(SandboxValidationError):
        asyncio.run(run_python({"code": "import os\nprint(os.getcwd())"}))
    with pytest.raises(SandboxValidationError):
        asyncio.run(run_python({"code": "print(open('secret.txt').read())"}))


def test_tool_permissions_match_personas() -> None:
    alex_tools = set(tool_permission_manager.tools_for(_profile("alex")))
    mia_tools = set(tool_permission_manager.tools_for(_profile("mia")))
    ethan_tools = set(tool_permission_manager.tools_for(_profile("ethan")))
    assert alex_tools == {
        "academic_search",
        "answer_quality_check",
        "calculator",
        "citation_verification",
        "datetime",
        "exercise_generate",
        "knowledge_retrieval",
        "pdf_reader",
        "python_sandbox",
        "statistics",
        "data_visualization",
        "unit_converter",
        "web_search",
        "use_skill",
    }
    assert mia_tools == {
        "answer_quality_check",
        "calculator",
        "datetime",
        "data_visualization",
        "exercise_generate",
        "unit_converter",
        "web_page_reader",
        "web_search",
        "knowledge_retrieval",
        "learning_analytics_query",
        "course_profile_query",
        "course_relation_query",
        "knowledge_graph_query",
        "learning_evidence_query",
        "learning_resource_query",
        "major_knowledge_search",
        "text_file_reader",
        "pdf_reader",
        "document_reader",
        "spreadsheet_reader",
        "file_search",
        "document_export",
        "statistics",
        "python_sandbox",
        "use_skill",
    }
    assert ethan_tools == {
        "calculator",
        "datetime",
        "python_sandbox",
        "statistics",
        "unit_converter",
        "web_search",
        "source_comparison",
        "knowledge_retrieval",
        "use_skill",
    }
    # 未配置的工具不会下发，避免越权调用
    assert "python_sandbox" in tool_permission_manager.tools_for(_profile("mia"))
    assert "statistics" in tool_permission_manager.tools_for(_profile("mia"))
    assert "data_visualization" not in tool_permission_manager.tools_for(_profile("ethan"))
    # 文件工具只授权给助教，避免用户文件内容暴露给无关 Agent
    assert "text_file_reader" not in tool_permission_manager.tools_for(_profile("alex"))
    assert "file_search" not in tool_permission_manager.tools_for(_profile("ethan"))
    assert "document_export" not in tool_permission_manager.tools_for(_profile("ethan"))


def test_tool_registration_validates_metadata() -> None:
    fresh = ToolRegistry()
    fresh.register(_tool())
    assert fresh.names() == ["demo_tool"]

    with pytest.raises(ValueError, match="重复注册"):
        fresh.register(_tool())

    invalid_cases = [
        {"name": "Bad-Name"},
        {"category": "unregistered"},
        {"risk_level": "extreme"},
        {"security_level": "unknown"},
        {"version": "1.0"},
        {"timeout_seconds": 0},
        {"requires_isolation": True},
        {"parameters": {"type": "array"}},
    ]
    for overrides in invalid_cases:
        with pytest.raises(ValueError):
            ToolRegistry().register(_tool(**overrides))


def test_registered_tools_expose_complete_metadata() -> None:
    for tool in tool_registry.all():
        tool.validate()
        summary = tool.summary()
        assert summary["version"]
        assert summary["category"]
        assert summary["security_level"] in {"safe", "restricted", "isolated"}
        assert summary["permission"] == "agent_profile"
        assert isinstance(summary["tags"], list)
    sandbox = tool_registry.get("python_sandbox")
    assert sandbox.security_level == "isolated"
    assert sandbox.category == "data"


def test_tool_registry_audit_reports_permission_coverage() -> None:
    fresh = ToolRegistry()
    fresh.register(_tool())
    result = fresh.audit({"demo_tool": ["alex"], "ghost_tool": ["mia"]})
    assert result["ok"] is False
    assert any("ghost_tool" in item["issue"] for item in result["problems"])
    assert result["by_category"]["general"] == ["demo_tool"]

    unused = fresh.audit({"demo_tool": []})
    assert unused["ok"] is True
    assert any("未授权" in item["issue"] for item in unused["warnings"])


def test_tool_protocol_leak_is_detected_and_filtered() -> None:
    from app.agents.executor import _StreamLeakGuard, detect_tool_protocol_leak

    assert detect_tool_protocol_leak("正常回答") is False
    assert detect_tool_protocol_leak("<｜｜DSML｜｜ calls>") is True
    assert detect_tool_protocol_leak("```\n<function_calls>") is True

    guard = _StreamLeakGuard()
    assert guard.feed("第一段") == ""  # 尾部可能是半个标记，先保留
    forwarded = guard.feed("正常文本继续输出" * 3)
    assert forwarded.startswith("第一段")
    assert guard.leaked is False
    leaked_output = guard.feed("<｜｜DSML｜｜ calls>")
    assert "<｜｜DSML｜｜" not in leaked_output
    assert guard.leaked is True
    assert guard.flush() == ""
    # 泄漏后不再转发任何内容
    assert guard.feed("剩余内容") == ""

    normal = _StreamLeakGuard()
    normal.feed("完整回答")
    assert normal.flush() == "完整回答"


def test_dsml_compat_adapter_parses_non_native_tool_calls() -> None:
    from app.model.dsml import parse_dsml_tool_calls

    open_tag = "<" + "｜｜DSML｜｜"
    close_tag = "</" + "｜｜DSML｜｜"
    payload = '第一行\n第二行",\n        "margin": 3'
    text = (
        f"{open_tag} tool_calls>\n"
        f'{open_tag} invoke name="document_export">\n'
        f'{open_tag} parameter name="filename" string="true">营收分析</{open_tag[1:]} parameter>\n'
        f'{open_tag} parameter name="content" string="true">{payload}</{open_tag[1:]} parameter>\n'
        f'{open_tag} parameter name="max_rows">10</{open_tag[1:]} parameter>\n'
        f"{close_tag} invoke>\n"
        f"{close_tag} tool_calls>"
    )
    calls = parse_dsml_tool_calls(text)
    assert len(calls) == 1
    call = calls[0]
    assert call.name == "document_export"
    assert call.protocol == "dsml_compat"
    assert call.arguments == {
        "filename": "营收分析",
        "content": payload,
        "max_rows": 10,
    }
    assert parse_dsml_tool_calls("普通文本，没有工具调用") == []
    assert parse_dsml_tool_calls(f'{open_tag} invoke name="Bad Name">x') == []


def test_dsml_compat_adapter_tolerates_common_leak_variants() -> None:
    from app.model.dsml import parse_dsml_tool_calls

    open_tag = "<" + "｜｜DSML｜｜"
    close_body = "</" + "｜｜DSML｜｜"

    # 属性顺序不同 + 单引号 + 标签内空白
    reordered = (
        f"{open_tag} invoke  string=\"true\"  name='text_file_reader' >"
        f"{open_tag} parameter string='true' name='path'>课程笔记.md{close_body} parameter>"
        f"{close_body} invoke>"
    )
    calls = parse_dsml_tool_calls(reordered)
    assert len(calls) == 1
    assert calls[0].name == "text_file_reader"
    assert calls[0].arguments == {"path": "课程笔记.md"}

    # 流式被截断：缺失所有闭合标签时仍解析出已收到的内容
    truncated = (
        f"{open_tag} invoke name=\"document_export\">"
        f"{open_tag} parameter name=\"filename\" string=\"true\">资料整理"
        f"{open_tag} parameter name=\"content\" string=\"true\">第一段内容"
    )
    calls = parse_dsml_tool_calls(truncated)
    assert len(calls) == 1
    assert calls[0].arguments["filename"] == "资料整理"
    assert calls[0].arguments["content"] == "第一段内容"

    # 半角竖线变体 + 数字参数按 JSON 解析
    ascii_variant = (
        "<||DSML||invoke name=\"spreadsheet_reader\">"
        "<||DSML||parameter name=\"max_rows\">10</||DSML||parameter>"
        "</||DSML||invoke>"
    )
    calls = parse_dsml_tool_calls(ascii_variant)
    assert len(calls) == 1
    assert calls[0].name == "spreadsheet_reader"
    assert calls[0].arguments == {"max_rows": 10}

    # 闭合标签带空格时不应残留在参数值中
    spaced_close = (
        f"{open_tag} invoke name=\"file_search\">"
        f"{open_tag} parameter name=\"query\" string=\"true\">机会成本"
        f"{close_body} parameter >{close_body} invoke>"
    )
    calls = parse_dsml_tool_calls(spaced_close)
    assert calls[0].arguments == {"query": "机会成本"}

    assert parse_dsml_tool_calls(f"{open_tag} invoke name=\"Bad Name\">x") == []


def test_dsml_repair_only_accepts_authorized_tools() -> None:
    from app.model.dsml import detect_tool_protocol_leak, repair_dsml_calls

    open_tag = "<" + "｜｜DSML｜｜"
    close_tag = "</" + "｜｜DSML｜｜"
    text = (
        "先说明一下。"
        f"{open_tag} invoke name=\"document_export\">"
        f"{open_tag} parameter name=\"filename\" string=\"true\">资料整理"
        f"{close_tag} parameter>"
        f"{close_tag} invoke>"
    )
    content, calls = repair_dsml_calls(text, {"document_export"})
    assert content == "先说明一下。"
    assert [call.name for call in calls] == ["document_export"]
    assert calls[0].protocol == "dsml_compat"

    # 未授权工具不能通过兼容适配器绕过权限
    content, calls = repair_dsml_calls(text, {"text_file_reader"})
    assert calls == []
    assert detect_tool_protocol_leak(content) is True

    # 无泄漏时原样返回，不产生调用
    assert repair_dsml_calls("普通文本", {"document_export"}) == ("普通文本", [])


def test_live_tool_audit_has_no_problems() -> None:
    usage: dict[str, list[str]] = {}
    for profile in registry.all():
        for permission in profile.tool_permissions:
            if permission.name == "use_skill":
                continue
            usage.setdefault(permission.name, []).append(profile.id)
    result = tool_registry.audit(usage)
    assert result["ok"] is True
    assert result["tool_count"] == 27
    assert set(result["by_category"]) >= {"math", "datetime", "data", "web", "file"}
    assert result["warnings"] == []


def test_statistics_describe_matches_real_values() -> None:
    result = asyncio.run(
        statistics({"action": "describe", "data": [2, 4, 4, 4, 5, 5, 7, 9]})
    )
    assert result["count"] == 8
    assert result["mean"] == 5
    assert result["median"] == 4.5
    assert result["mode"] == [4]
    assert result["variance"] == pytest.approx(4.5714285714, abs=1e-9)
    assert result["std"] == pytest.approx(2.1380899353, abs=1e-9)
    assert result["population_variance"] == pytest.approx(4.0)
    assert (result["q1"], result["q3"], result["iqr"]) == (4, 5.5, 1.5)
    with pytest.raises(ValueError):
        asyncio.run(statistics({"action": "describe", "data": [1, True, 3]}))


def test_statistics_correlation_and_regression() -> None:
    pearson = asyncio.run(
        statistics(
            {
                "action": "correlation",
                "x": [1, 2, 3, 4, 5],
                "y": [2, 4, 6, 8, 10],
            }
        )
    )
    assert pearson["r"] == 1.0
    assert pearson["p_value"] == 0.0
    assert pearson["interpretation"] == "强正相关"
    assert pearson["significant_at_0.05"] is True

    spearman = asyncio.run(
        statistics(
            {
                "action": "correlation",
                "method": "spearman",
                "x": [1, 2, 3, 4, 5],
                "y": [1, 4, 9, 16, 25],
            }
        )
    )
    assert spearman["r"] == 1.0

    regression = asyncio.run(
        statistics(
            {
                "action": "regression",
                "x": [1, 2, 3, 4, 5],
                "y": [2, 4, 5, 4, 5],
            }
        )
    )
    assert regression["slope"] == pytest.approx(0.6)
    assert regression["intercept"] == pytest.approx(2.2)
    assert regression["r2"] == pytest.approx(0.6)
    with pytest.raises(ValueError):
        asyncio.run(
            statistics({"action": "regression", "x": [1, 1, 1], "y": [1, 2, 3]})
        )
    with pytest.raises(ValueError):
        asyncio.run(
            statistics({"action": "correlation", "x": [1, 2, 3], "y": [1, 2]})
        )


def test_statistics_ttest_uses_real_t_distribution() -> None:
    one_sample = asyncio.run(
        statistics(
            {
                "action": "ttest",
                "test": "one_sample",
                "data": list(range(1, 12)),
                "popmean": 4,
            }
        )
    )
    assert one_sample["t"] == pytest.approx(2.0)
    assert one_sample["df"] == 10
    assert one_sample["p_value"] == pytest.approx(0.0733880348, abs=1e-9)
    assert one_sample["significant_at_0.05"] is False

    paired = asyncio.run(
        statistics(
            {
                "action": "ttest",
                "test": "paired",
                "x": [1, 2, 3, 4],
                "y": [1, 1, 2, 2],
            }
        )
    )
    assert paired["df"] == 3
    assert 0 < paired["p_value"] < 1

    independent = asyncio.run(
        statistics(
            {
                "action": "ttest",
                "test": "independent_welch",
                "x": [1, 2, 3, 4, 5],
                "y": [6, 7, 8, 9, 10],
            }
        )
    )
    assert independent["t"] < 0
    assert independent["significant_at_0.05"] is True
    with pytest.raises(ValueError):
        asyncio.run(
            statistics(
                {
                    "action": "ttest",
                    "test": "paired",
                    "x": [1, 2, 3],
                    "y": [1, 2],
                }
            )
        )


def test_data_visualization_returns_renderable_bar_and_pie_spec() -> None:
    bar = asyncio.run(
        data_visualization(
            {
                "chart_type": "bar",
                "title": "各季度营收",
                "labels": ["Q1", "Q2", "Q3"],
                "data": [120, 150, 180],
            }
        )
    )
    assert bar["labels"] == ["Q1", "Q2", "Q3"]
    assert bar["series"][0]["data"] == [120, 150, 180]
    assert bar["summary"]["sum"] == 450
    assert "code" not in bar

    pie = asyncio.run(
        data_visualization(
            {
                "chart_type": "pie",
                "title": "支出结构",
                "labels": ["教学", "科研"],
                "data": [30, 70],
            }
        )
    )
    assert [item["percent"] for item in pie["items"]] == [30, 70]
    with pytest.raises(ValueError):
        asyncio.run(
            data_visualization(
                {"chart_type": "bar", "title": "错误", "labels": ["A"], "data": [1, 2]}
            )
        )


def test_data_visualization_returns_real_scatter_and_histogram_data() -> None:
    scatter = asyncio.run(
        data_visualization(
            {
                "chart_type": "scatter",
                "title": "身高体重",
                "x": [160, 170, 180],
                "y": [55, 65, 75],
            }
        )
    )
    assert scatter["points"][1] == {"x": 170, "y": 65}
    assert scatter["series"][0]["data"] == [[160, 55], [170, 65], [180, 75]]

    histogram = asyncio.run(
        data_visualization(
            {
                "chart_type": "histogram",
                "title": "成绩分布",
                "data": [1, 2, 3, 4],
                "bins": 2,
            }
        )
    )
    assert len(histogram["bins"]) == 2
    assert sum(bin_item["count"] for bin_item in histogram["bins"]) == 4
    assert histogram["bins"][-1]["upper"] == 4

    distribution = asyncio.run(
        data_visualization(
            {
                "chart_type": "distribution",
                "title": "成绩分布",
                "data": [1, 2, 3, 4],
                "bins": 2,
            }
        )
    )
    assert [series["name"] for series in distribution["series"]] == ["频数", "密度"]


def test_unit_converter_handles_length_mass_data_and_number_units() -> None:
    length = asyncio.run(
        unit_converter(
            {"category": "length", "value": 1.5, "from_unit": "km", "to_unit": "m"}
        )
    )
    assert length["output"]["value"] == 1500
    assert length["conversion_factor"] == 1000

    alias = asyncio.run(
        unit_converter(
            {"category": "length", "value": 1, "from_unit": "公里", "to_unit": "米"}
        )
    )
    assert alias["output"]["value"] == 1000

    mass = asyncio.run(
        unit_converter(
            {"category": "mass", "value": 3, "from_unit": "斤", "to_unit": "kg"}
        )
    )
    assert mass["output"]["value"] == 1.5

    data = asyncio.run(
        unit_converter(
            {"category": "data", "value": 1, "from_unit": "gb", "to_unit": "mb"}
        )
    )
    assert data["output"]["value"] == 1024
    assert "1024" in data["note"]

    number = asyncio.run(
        unit_converter(
            {"category": "number", "value": 1.5, "from_unit": "亿", "to_unit": "万"}
        )
    )
    assert number["output"]["value"] == 15000


def test_unit_converter_handles_temperature_and_rejects_invalid_units() -> None:
    to_fahrenheit = asyncio.run(
        unit_converter(
            {"category": "temperature", "value": 100, "from_unit": "摄氏度", "to_unit": "f"}
        )
    )
    assert to_fahrenheit["output"]["value"] == 212
    assert to_fahrenheit["conversion_factor"] is None

    to_celsius = asyncio.run(
        unit_converter(
            {"category": "temperature", "value": 32, "from_unit": "f", "to_unit": "c"}
        )
    )
    assert to_celsius["output"]["value"] == 0

    to_kelvin = asyncio.run(
        unit_converter(
            {"category": "temperature", "value": 0, "from_unit": "c", "to_unit": "k"}
        )
    )
    assert to_kelvin["output"]["value"] == 273.15

    with pytest.raises(ValueError):
        asyncio.run(
            unit_converter(
                {"category": "length", "value": 1, "from_unit": "km", "to_unit": "kg"}
            )
        )
    with pytest.raises(ValueError):
        asyncio.run(
            unit_converter(
                {"category": "mass", "value": True, "from_unit": "kg", "to_unit": "g"}
            )
        )


def test_tool_context_enforces_call_limits() -> None:
    context = ToolContext(
        agent_id="alex",
        task_id="t",
        conversation_id="c",
        max_calls={"calculator": 1},
    )
    assert context.can_call("calculator") == (True, None)
    context.record("calculator")
    allowed, reason = context.can_call("calculator")
    assert allowed is False and "上限" in (reason or "")
    assert context.can_call("python_sandbox")[0] is False


def test_skills_load_execute_and_are_permission_scoped() -> None:
    registry.load()
    skills_registry.load()
    alex = _profile("alex")
    execution = skills_registry.execute(alex, "concept_explanation", {"concept": "机会成本"})
    payload = execution.to_payload()
    assert payload["skill"] == "concept_explanation"
    assert len(payload["steps"]) >= 3
    assert "definition" in payload["output_fields"]
    assert {skill.name for skill in skills_registry.for_agent("mia")} == {
        "knowledge_organization",
        "problem_decomposition",
        "learning_assistance",
        "information_summarization",
        "knowledge_gap_detection",
        "explanation_adaptation",
        "digital_economy_analysis",
        "platform_economy_analysis",
        "ai_concept_analysis",
        "llm_mechanism_explanation",
        "learning_transfer",
        "misconception_detection",
        "discussion_moderation",
        "collaborative_synthesis",
        "knowledge_synthesis",
        # 第 6 轮：Mia 接入专业知识中心新增的 8 个专业 Skill
        "cross_course_knowledge_linking",
        "learning_state_visualization",
        "learning_difficulty_prediction",
        "major_concept_explanation",
        "personalized_learning_path",
        "teaching_reflection_assistant",
        "knowledge_point_relation_query",
        "course_structure_analysis",
        "data_cleaning",
        "exploratory_data_analysis",
        "statistical_analysis",
        "regression_analysis",
        "data_interpretation",
    }
    with pytest.raises(SkillPermissionError):
        skills_registry.execute(_profile("mia"), "concept_explanation", {"concept": "x"})
    with pytest.raises(ValueError):
        skills_registry.execute(alex, "concept_explanation", {})
    for profile in registry.all():
        assert all(skill.execution_logic for skill in profile.skills)


def test_skill_specs_have_complete_metadata() -> None:
    registry.load()
    skills_registry.load()
    for profile in registry.all():
        for skill in profile.skills:
            assert skill.id
            assert skill.version
            assert skill.category != "method"
            assert skill.trigger_conditions
            assert skill.limitations
            assert skill.error_handling
            assert skill.required_inputs


def test_skill_matching_prefers_concept_skill_for_definition_question() -> None:
    registry.load()
    skills_registry.load()
    alex = _profile("alex")
    matches = skills_registry.match(alex, "请解释什么是边际成本，并举例说明", limit=3)
    assert matches
    assert matches[0].skill.name == "concept_explanation"
    assert "concept" in [item.skill.category for item in matches]


def test_skill_missing_input_reports_required_field() -> None:
    registry.load()
    skills_registry.load()
    with pytest.raises(SkillInputError) as exc:
        skills_registry.execute(_profile("alex"), "concept_explanation", {})
    assert "concept" in str(exc.value)


def test_agent_behavior_policies_are_distinct() -> None:
    registry.load()
    alex = registry.get("alex")
    mia = registry.get("mia")
    ethan = registry.get("ethan")
    assert alex.behavior.decision_style != mia.behavior.decision_style
    assert mia.behavior.decision_style != ethan.behavior.decision_style
    assert alex.behavior.preferred_skills != ethan.behavior.preferred_skills
    assert "定义" in alex.system_prompt
    assert "拆解" in mia.system_prompt
    assert "反例" in ethan.system_prompt


_DDG_HTML = """
<div class="result results_links web-result">
  <h2 class="result__title">
    <a rel="nofollow" class="result__a" href="https://www.moe.gov.cn/a.html">教育部发布&lt;人工智能+教育&gt;通知</a>
  </h2>
  <a class="result__snippet" href="https://www.moe.gov.cn/a.html">计划提出 <b>2027</b> 年目标，推动 <b>教育</b> 数字化。</a>
</div>
<div class="result results_links web-result">
  <h2 class="result__title">
    <a rel="nofollow" class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fpaper%3Fid%3D7">A paper about AI</a>
  </h2>
  <span class="result__timestamp">2025-03-01</span>
  <a class="result__snippet" href="#">Abstract text</a>
</div>
"""


def test_web_search_parser_extracts_ddg_markup() -> None:
    results = parse_duckduckgo_html(_DDG_HTML)
    assert len(results) == 2
    first, second = results
    assert first["title"] == "教育部发布<人工智能+教育>通知"
    assert first["url"] == "https://www.moe.gov.cn/a.html"
    assert first["snippet"] == "计划提出 2027 年目标，推动 教育 数字化。"
    # DuckDuckGo 的跳转链接需要还原为真实目标地址
    assert second["url"] == "https://example.org/paper?id=7"
    assert second["published_at"] == "2025-03-01"
    assert second["snippet"] == "Abstract text"


_ARXIV_ATOM = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/abs/2404.10981v1</id>
    <title>Graph Retrieval-Augmented Generation: A Survey</title>
    <summary>  A survey of graph RAG. </summary>
    <published>2024-04-16T17:54:33Z</published>
  </entry>
  <entry>
    <id>http://arxiv.org/abs/2401.00001v2</id>
    <title>Another Paper</title>
    <summary>Abstract.</summary>
    <published>2024-01-01T00:00:00Z</published>
  </entry>
</feed>
"""

_SO360_HTML = """
<li class="res-list" data-result-type="normal">
  <h3 class="res-title"><a href="https://www.so.com/link?m=x" data-mdurl="https://finance.sina.com.cn/a.shtml">督促<em>平台</em>提高算法透明度</a></h3>
  <p class="res-desc">市场监管总局已明确回应，将督促平台企业提高<em>算法</em>透明度。</p>
</li>
<li class="res-list">
  <h3 class="res-title"><a href="#">无真实地址的聚合卡片</a></h3>
</li>
<li class="res-list" data-result-type="normal">
  <h3 class="res-title"><a href="https://www.so.com/link?m=y" data-mdurl="https://news.qq.com/rain/a/20250107A0615000">快手将提升算法透明度</a></h3>
</li>
"""


def test_web_search_parser_extracts_arxiv_atom() -> None:
    results = parse_arxiv_atom(_ARXIV_ATOM)
    assert len(results) == 2
    first = results[0]
    assert first["title"] == "Graph Retrieval-Augmented Generation: A Survey"
    assert first["url"] == "https://arxiv.org/abs/2404.10981v1"
    assert first["snippet"] == "A survey of graph RAG."
    assert first["published_at"] == "2024-04-16"


def test_web_search_parser_extracts_so360_markup() -> None:
    results = parse_so360_html(_SO360_HTML)
    assert len(results) == 2
    first = results[0]
    assert first["title"] == "督促平台提高算法透明度"
    assert first["url"] == "https://finance.sina.com.cn/a.shtml"
    assert "算法透明度" in first["snippet"]
    # 没有 data-mdurl 的聚合卡片会被跳过，避免返回不可核验链接
    assert all("so.com" not in item["url"] for item in results)


def test_web_access_guard_blocks_ssrf_targets() -> None:
    blocked = [
        "file:///C:/Windows/win.ini",
        "http://localhost:8000/api",
        "http://127.0.0.1/",
        "http://10.1.2.3/",
        "http://192.168.1.1/admin",
        "http://[::1]/",
        "http://metadata.google.internal/computeMetadata/v1/",
    ]
    for url in blocked:
        with pytest.raises(WebAccessError):
            asyncio.run(ensure_public_url(url))
    assert asyncio.run(ensure_public_url("https://example.com/")) == "https://example.com/"


def test_web_search_validates_arguments() -> None:
    with pytest.raises(ValueError):
        asyncio.run(web_search({"query": "   "}))
    with pytest.raises(ValueError):
        asyncio.run(web_search({"query": "ai", "max_results": 0}))
    with pytest.raises(ValueError):
        asyncio.run(web_search({"queries": ["a", "b", "c", "d"]}))


def test_web_search_live_returns_real_results() -> None:
    try:
        result = asyncio.run(web_search({"query": "人工智能 教育", "max_results": 3}))
    except WebAccessError as exc:
        pytest.skip(f"当前环境网络不可用：{exc}")
    engine = result["engine"]
    assert engine.split("+")[0] in {"duckduckgo", "arxiv", "so360"}
    assert result["queries"] == ["人工智能 教育"]
    assert result["count"] >= 1
    assert result["no_results"] is False
    first = result["results"][0]
    assert first["query"] == "人工智能 教育"
    assert first["title"]
    assert first["url"].startswith("http")
    assert first["source"] and "." in first["source"]
    assert sum(result["by_source"].values()) == result["count"]


_PAGE_HTML = """
<html><head>
<title>人工智能教育研究报告</title>
<meta name="description" content="报告摘要">
<meta property="article:published_time" content="2026-03-15T09:00:00+08:00">
<script>window.tracker = 'should-not-appear';</script>
<style>.hidden { display: none; }</style>
</head><body>
<nav>首页 关于我们 联系方式</nav>
<header>站点标题不应出现在正文</header>
<article>
<h1>研究背景</h1>
<p>第一段 <b>正文</b> 内容。</p>
<p>第二段内容，用于测试段落提取。</p>
<ul><li>要点一</li><li>要点二</li></ul>
<a href="/paper/1">论文一</a>
<a href="https://example.org/abs?id=2">论文二</a>
<a href="/paper/1">重复链接</a>
<a href="javascript:void(0)">无效链接</a>
</article>
<footer>版权所有</footer>
</body></html>
"""


def test_web_page_reader_extracts_article_offline() -> None:
    parser = parse_article(_PAGE_HTML)
    text = parser.body_text()
    assert parser.title == "人工智能教育研究报告"
    assert parser.description == "报告摘要"
    assert parser.published_at == "2026-03-15T09:00:00+08:00"
    assert "第一段 正文 内容。" in text
    assert "第二段内容，用于测试段落提取。" in text
    assert "要点一" in text and "要点二" in text
    assert "should-not-appear" not in text
    assert "首页" not in text
    assert "版权所有" not in text
    links = parser.result_links("https://example.com/news/1")
    assert [item["url"] for item in links] == [
        "https://example.com/paper/1",
        "https://example.org/abs?id=2",
    ]


def test_web_page_reader_validates_arguments() -> None:
    with pytest.raises(ValueError):
        asyncio.run(web_page_reader({"url": "  "}))
    with pytest.raises(ValueError):
        asyncio.run(web_page_reader({"url": "https://example.com", "max_chars": 100}))
    with pytest.raises(ValueError):
        asyncio.run(web_page_reader({"url": "https://example.com", "include_links": "yes"}))
    with pytest.raises(WebAccessError):
        asyncio.run(web_page_reader({"url": "file:///C:/Windows/win.ini"}))


def test_web_page_reader_live_reads_example_domain() -> None:
    try:
        result = asyncio.run(
            web_page_reader({"url": "https://example.com/", "include_links": True})
        )
    except WebAccessError as exc:
        pytest.skip(f"当前环境网络不可用：{exc}")
    assert "Example Domain" in result["title"]
    assert "Example Domain" in result["content"]
    assert result["url"].startswith("https://example.com")
    assert result["content_chars"] >= 10
    assert result["truncated"] is False


_CROSSREF_PAYLOAD = {
    "message": {
        "items": [
            {
                "DOI": "10.1234/abc",
                "title": ["<jats:title>AI in Education</jats:title>"],
                "author": [
                    {"given": "Ada", "family": "Lovelace"},
                    {"name": "Alan Turing"},
                ],
                "issued": {"date-parts": [[2024, 5]]},
                "URL": "https://doi.org/10.1234/abc",
                "abstract": "<jats:p>Abstract text here.</jats:p>",
                "container-title": ["Journal of AI"],
                "type": "journal-article",
            },
            {"DOI": "10.1234/no-title", "title": [], "author": []},
        ]
    }
}

_ARXIV_XML = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
  <entry>
    <id>http://arxiv.org/abs/2403.14702v1</id>
    <title>Large language model-powered chatbots</title>
    <published>2024-03-16T23:50:19Z</published>
    <link href="https://arxiv.org/abs/2403.14702v1" rel="alternate" type="text/html"/>
    <summary>This research explores   chatbot technology.</summary>
    <arxiv:doi>10.1234/arxiv.001</arxiv:doi>
    <author><name>Achraf Hsain</name></author>
    <author><name>Hamza El Housni</name></author>
  </entry>
</feed>
"""


def test_academic_search_parses_crossref_items_offline() -> None:
    items = parse_crossref_items(_CROSSREF_PAYLOAD)
    assert len(items) == 1
    item = items[0]
    assert item["title"] == "AI in Education"
    assert item["authors"] == ["Ada Lovelace", "Alan Turing"]
    assert item["year"] == 2024
    assert item["doi"] == "10.1234/abc"
    assert item["abstract"] == "text here."
    assert item["venue"] == "Journal of AI"
    assert item["source"] == "crossref"


def test_academic_search_parses_arxiv_feed_offline() -> None:
    items = parse_arxiv_feed(_ARXIV_XML)
    assert len(items) == 1
    item = items[0]
    assert item["title"] == "Large language model-powered chatbots"
    assert item["authors"] == ["Achraf Hsain", "Hamza El Housni"]
    assert item["year"] == 2024
    assert item["doi"] == "10.1234/arxiv.001"
    assert item["url"] == "https://arxiv.org/abs/2403.14702v1"
    assert item["abstract"] == "This research explores chatbot technology."
    assert item["source"] == "arxiv"


def test_academic_search_validates_arguments() -> None:
    with pytest.raises(ValueError):
        asyncio.run(academic_search({"query": "   "}))
    with pytest.raises(ValueError):
        asyncio.run(academic_search({"query": "ai", "max_results": 11}))
    with pytest.raises(ValueError):
        asyncio.run(academic_search({"query": "ai", "year_from": "2020"}))
    with pytest.raises(ValueError):
        asyncio.run(academic_search({"query": "ai", "sources": ["google_scholar"]}))


def test_academic_search_live_returns_real_papers() -> None:
    try:
        result = asyncio.run(
            academic_search(
                {"query": "large language model education", "max_results": 3}
            )
        )
    except WebAccessError as exc:
        pytest.skip(f"当前环境网络不可用：{exc}")
    assert result["count"] >= 1
    assert result["by_source"].get("crossref", 0) >= 1
    first = result["results"][0]
    assert first["title"]
    assert first["url"].startswith("http")
    assert first["sources"]
    assert isinstance(first["authors"], list)


_RECORD = {
    "title": "Deep learning",
    "authors": ["Yann LeCun", "Yoshua Bengio", "Geoffrey Hinton"],
    "year": 2015,
    "doi": "10.1038/nature14539",
    "url": "https://doi.org/10.1038/nature14539",
    "venue": "Nature",
    "type": "journal-article",
}


def test_citation_normalize_doi_handles_common_forms() -> None:
    assert normalize_doi("https://doi.org/10.1038/nature14539") == "10.1038/nature14539"
    assert normalize_doi("DOI: 10.1000/xyz.123") == "10.1000/xyz.123"
    assert normalize_doi("doi:10.1000/xyz.") == "10.1000/xyz"
    assert normalize_doi("not a doi") is None
    assert normalize_doi("") is None


def test_citation_compare_claim_flags_field_mismatches() -> None:
    assert title_similarity("Deep learning", "deep learning") == 1.0
    assert title_similarity("Deep learning", "Quantum computing") < 0.3

    matched = compare_claim(
        _RECORD, title="Deep learning", authors=["LeCun"], year=2015
    )
    assert matched["mismatches"] == []
    assert matched["title_similarity"] == 1.0
    assert "title" in matched["checked_fields"]

    mismatched = compare_claim(
        _RECORD, title="Shallow learning methods", authors=["Someone Else"], year=1999
    )
    fields = {item["field"] for item in mismatched["mismatches"]}
    assert fields == {"title", "authors", "year"}


def test_citation_verification_validates_arguments() -> None:
    with pytest.raises(ValueError):
        asyncio.run(citation_verification({}))
    with pytest.raises(ValueError):
        asyncio.run(citation_verification({"doi": "10.1000/x", "authors": "LeCun"}))
    with pytest.raises(ValueError):
        asyncio.run(citation_verification({"doi": "10.1000/x", "year": "2015"}))


def test_citation_verification_live_verifies_real_doi() -> None:
    try:
        result = asyncio.run(
            citation_verification(
                {"doi": "https://doi.org/10.1038/nature14539", "year": 2015}
            )
        )
    except WebAccessError as exc:
        pytest.skip(f"当前环境网络不可用：{exc}")
    assert result["status"] == "verified"
    assert result["doi_checked"] == "10.1038/nature14539"
    assert result["record"]["doi"] == "10.1038/nature14539"
    assert "Deep learning" in result["record"]["title"]
    assert result["mismatches"] == []


def test_citation_verification_live_reports_unknown_doi() -> None:
    try:
        result = asyncio.run(
            citation_verification({"doi": "10.9999/definitely-not-real-xyz-001"})
        )
    except WebAccessError as exc:
        pytest.skip(f"当前环境网络不可用：{exc}")
    assert result["status"] == "not_found"
    assert result["record"] is None
    assert "不能确认" in result["note"]


_COMPARE_SOURCES = [
    {
        "title": "教育部人工智能教育行动计划",
        "url": "https://www.moe.gov.cn/a.html",
        "published_at": "2026-04-10",
        "content": (
            "行动计划提出，到2027年中小学人工智能课程普及率达到60%。"
            "该计划明确了课程建设与教师培训任务。"
        ),
        "claims": [{"key": "普及率", "value": "60%"}],
    },
    {
        "title": "某博客评论",
        "url": "https://medium.com/@author/post",
        "published_at": "2019-01-01",
        "content": (
            "作者认为，目前中小学人工智能课程普及率约为45%。"
            "这个数字显然低估了实际推进速度。未来可能继续上升。"
        ),
        "claims": [{"key": "普及率", "value": "45%"}],
    },
]


def test_source_comparison_profiles_and_conflicts() -> None:
    result = asyncio.run(source_comparison({"sources": _COMPARE_SOURCES}))
    assert result["source_count"] == 2
    gov, blog = result["sources"]
    assert gov["reliability"]["score"] > blog["reliability"]["score"]
    assert blog["reliability"]["level"] == "low"
    assert gov["outdated"] is False
    assert blog["outdated"] is True
    assert result["outdated_sources"] == [1]
    assert result["most_reliable"]["index"] == 0
    assert blog["sentence_stats"]["opinion"] >= 1
    assert blog["sentence_stats"]["speculation"] >= 1

    claim_conflicts = [item for item in result["conflicts"] if item["type"] == "claim"]
    numeric_conflicts = [
        item for item in result["conflicts"] if item["type"] == "numeric"
    ]
    assert claim_conflicts and claim_conflicts[0]["key"] == "普及率"
    assert numeric_conflicts and numeric_conflicts[0]["key"] == "%"
    assert isinstance(result["shared_keywords"], list)


def test_source_comparison_validates_arguments() -> None:
    with pytest.raises(ValueError):
        asyncio.run(source_comparison({"sources": [_COMPARE_SOURCES[0]]}))
    with pytest.raises(ValueError):
        asyncio.run(
            source_comparison(
                {"sources": [{"title": "A", "content": "x"}, {"title": "B"}]}
            )
        )
    with pytest.raises(ValueError):
        asyncio.run(source_comparison({"sources": "invalid"}))
