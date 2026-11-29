"""P8 能力验收：文档第七阶段「测试与验收」场景 1-10。

前置：后端已通过 `python run_server.py` 启动（默认 http://localhost:8000）。
脚本真实调用 API 与真实模型，工具结果从数据库日志读取；不使用 mock，
不伪造成功状态。任一场景失败都会如实记录为 FAIL，并在 p8_results.json 中保留证据。
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Callable

import httpx

BASE = "http://localhost:8000"
TIMEOUT = httpx.Timeout(120.0, connect=5.0)
POLL_INTERVAL = 2.0
MAX_WAIT = 360.0
TERMINAL = {"completed", "failed", "cancelled", "stopped"}

OUTPUT = Path(__file__).with_name("p8_results.json")
checks: list[dict[str, Any]] = []
evidence: dict[str, Any] = {}

ECON_SKILLS = {
    "microeconomics_analysis",
    "macroeconomics_analysis",
    "econometric_analysis",
    "industrial_economics_analysis",
    "game_theory_analysis",
    "market_structure_analysis",
    "cost_benefit_analysis",
    "digital_economy_analysis",
    "platform_economy_analysis",
    "business_model_analysis",
    "economic_case_study",
    "economic_modeling",
}
AI_SKILLS = {
    "ai_concept_analysis",
    "machine_learning_analysis",
    "deep_learning_analysis",
    "llm_mechanism_explanation",
    "agent_architecture_analysis",
    "algorithm_analysis",
    "code_explanation",
    "code_debugging",
    "data_processing",
    "machine_learning_experiment",
}
URL_RE = re.compile(r"https?://[^\s)\]}>，。；、\"'`（）【】]+")
DOI_RE = re.compile(r"10\.\d{4,9}/[^\s,，。；;\"'）)]+")


def check(name: str, passed: bool, detail: Any) -> None:
    checks.append({"name": name, "passed": bool(passed), "detail": detail})
    print(f"[{'PASS' if passed else 'FAIL'}] {name}: {detail}")


def wait_task(client: httpx.Client, task_id: str) -> dict[str, Any]:
    deadline = time.time() + MAX_WAIT
    while time.time() < deadline:
        task = client.get(f"/api/tasks/{task_id}").json()
        if task.get("status") in TERMINAL:
            return task
        time.sleep(POLL_INTERVAL)
    return client.get(f"/api/tasks/{task_id}").json()


def payload_of(call: dict[str, Any]) -> dict[str, Any]:
    raw = call.get("result")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            return {}
    return raw if isinstance(raw, dict) else {}


def inner_result(call: dict[str, Any]) -> dict[str, Any]:
    payload = payload_of(call)
    result = payload.get("result")
    if isinstance(result, dict):
        return result
    return payload


def succeeded(call: dict[str, Any]) -> bool:
    return call.get("status") == "success"


def skill_name_of(call: dict[str, Any]) -> str:
    args = call.get("arguments")
    if isinstance(args, dict):
        value = args.get("skill")
        if isinstance(value, str):
            return value
    return ""


def run_task(
    client: httpx.Client, title: str, agent_ids: list[str], content: str
) -> dict[str, Any]:
    conversation = client.post(
        "/api/conversations",
        json={"title": title, "selected_agent_ids": agent_ids},
    ).json()
    created = client.post(
        f"/api/conversations/{conversation['id']}/messages",
        json={"content": content},
    ).json()
    task = wait_task(client, created["task_id"])
    messages = client.get(
        f"/api/conversations/{conversation['id']}/messages"
    ).json()
    calls = client.get(f"/api/tasks/{created['task_id']}/tool-calls").json()
    if not calls:
        # 讨论任务在收尾瞬间可能先写任务状态、后提交工具日志，短暂等待后重读
        time.sleep(2.0)
        calls = client.get(f"/api/tasks/{created['task_id']}/tool-calls").json()
    return {
        "conversation_id": conversation["id"],
        "task_id": created["task_id"],
        "status": task.get("status"),
        "stop_reason": task.get("stop_reason"),
        "tokens": {
            "prompt": task.get("prompt_tokens"),
            "completion": task.get("completion_tokens"),
        },
        "tool_calls": calls,
        "assistant_messages": [
            {
                "agent_id": item.get("sender_agent_id"),
                "message_type": item.get("message_type"),
                "content": item.get("content") or "",
            }
            for item in messages
            if item.get("sender_type") == "agent"
        ],
    }


def corpus(task: dict[str, Any]) -> str:
    return "\n".join(item["content"] for item in task["assistant_messages"])


def skill_names(task: dict[str, Any]) -> set[str]:
    return {
        skill_name_of(call)
        for call in task["tool_calls"]
        if call.get("tool_name") == "use_skill"
        and succeeded(call)
        and skill_name_of(call)
    }


def tool_names(task: dict[str, Any], *, only_success: bool = False) -> set[str]:
    return {
        call.get("tool_name")
        for call in task["tool_calls"]
        if not only_success or succeeded(call)
    }


def calls_of(task: dict[str, Any], name: str) -> list[dict[str, Any]]:
    return [call for call in task["tool_calls"] if call.get("tool_name") == name]


def first_success(task: dict[str, Any], name: str) -> dict[str, Any] | None:
    for call in calls_of(task, name):
        if succeeded(call):
            return call
    return None


def calls_summary(task: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "agent": call.get("agent_id"),
            "tool": call.get("tool_name"),
            "status": call.get("status"),
            "skill": skill_name_of(call) or None,
            "error": (call.get("error") or "")[:200] or None,
        }
        for call in task["tool_calls"]
    ]


def record(key: str, task: dict[str, Any], **extra: Any) -> None:
    evidence[key] = {
        "task_id": task["task_id"],
        "conversation_id": task["conversation_id"],
        "status": task["status"],
        "stop_reason": task["stop_reason"],
        "tokens": task["tokens"],
        "agent_ids": sorted(
            {item["agent_id"] for item in task["assistant_messages"] if item["agent_id"]}
        ),
        "tool_calls": calls_summary(task),
        "assistant_chars": len(corpus(task)),
        **extra,
    }


def urls_in(text: str) -> set[str]:
    return {match.rstrip(".,;:!?`*）】") for match in URL_RE.findall(text)}


def allowed_urls(task: dict[str, Any]) -> set[str]:
    urls: set[str] = set()
    for call in task["tool_calls"]:
        if not succeeded(call):
            continue
        data = inner_result(call)
        name = call.get("tool_name")
        if name == "web_search":
            for item in data.get("results") or []:
                if isinstance(item, dict) and item.get("url"):
                    urls.add(str(item["url"]))
        elif name == "web_page_reader":
            if data.get("url"):
                urls.add(str(data["url"]))
            for item in data.get("links") or []:
                if isinstance(item, dict) and item.get("url"):
                    urls.add(str(item["url"]))
    cleaned = {item.rstrip("/") for item in urls}
    return cleaned | urls


# ---------------------------------------------------------------- 场景 1
def scenario_1(client: httpx.Client) -> None:
    task = run_task(
        client,
        "P8 场景1 经济学理论分析",
        ["alex"],
        (
            "请分析经济学中的「边际成本递增规律」：它成立的前提是什么、为什么会出现、"
            "现实中有哪些例子。\n"
            "要求：先调用 use_skill，从经济学领域的分析技能中自己判断并选择一个最合适的"
            "（如微观经济学分析、成本收益分析、市场结构分析等），按它的步骤作答；"
            "需要数值说明时再调用计算工具。"
            "不要编造具体企业和统计数据，举例可以定性描述。"
        ),
    )
    text = corpus(task)
    skills = skill_names(task)
    record("s1", task, skills=sorted(skills))
    check(
        "s1_completed",
        task["status"] == "completed" and len(text) >= 200,
        {"status": task["status"], "chars": len(text), "stop_reason": task["stop_reason"]},
    )
    check(
        "s1_econ_skill_selected",
        bool(skills & ECON_SKILLS),
        {"skills": sorted(skills), "econ": sorted(skills & ECON_SKILLS)},
    )
    check(
        "s1_theory_and_examples",
        "边际成本" in text
        and "递增" in text
        and any(word in text for word in ("前提", "假设", "条件"))
        and any(word in text for word in ("例如", "比如", "案例", "现实")),
        {"head": text[:200]},
    )


# ---------------------------------------------------------------- 场景 2
def scenario_2(client: httpx.Client) -> None:
    task = run_task(
        client,
        "P8 场景2 经济学计算",
        ["alex"],
        (
            "某企业总成本数据如下（产量 Q，总成本 TC，单位：元）：\n"
            "Q=0 → TC=100；Q=1 → 160；Q=2 → 230；Q=3 → 310；Q=4 → 400；Q=5 → 500。\n"
            "请完成：1) 调用 use_skill 选择一个最合适的成本/经济学分析技能；"
            "2) 逐单位计算边际成本 MC（每增加一单位产量的增量成本），"
            "并至少用 calculator 核对两个区间的 MC 数值；"
            "3) 结合数据解释边际成本递增的经济含义。"
            "所有数字必须来自计算，不要心算后直接给结论。"
        ),
    )
    text = corpus(task)
    skills = skill_names(task)
    calc = first_success(task, "calculator")
    values: list[Any] = []
    expressions: list[str] = []
    for call in calls_of(task, "calculator"):
        if not succeeded(call):
            continue
        data = inner_result(call)
        values.append(data.get("value"))
        expressions.append(str(data.get("expression") or (call.get("arguments") or {}).get("expression")))
    record("s2", task, skills=sorted(skills), calc_values=values, calc_expressions=expressions)
    check(
        "s2_completed",
        task["status"] == "completed" and len(text) >= 150,
        {"status": task["status"], "chars": len(text)},
    )
    check(
        "s2_econ_skill_selected",
        bool(skills & ECON_SKILLS),
        {"skills": sorted(skills)},
    )
    check(
        "s2_calculator_real",
        calc is not None and any(value in {60, 70, 80, 90, 100} for value in values),
        {"values": values, "expressions": expressions},
    )
    check(
        "s2_marginal_cost_increasing",
        all(word in text for word in ("60", "100", "边际成本", "递增")),
        {"head": text[:240]},
    )


# ---------------------------------------------------------------- 场景 3
def scenario_3(client: httpx.Client) -> None:
    task = run_task(
        client,
        "P8 场景3 数据分析",
        ["ethan"],
        (
            "这是一组某课程 10 次小测成绩：[12, 15, 14, 18, 21, 19, 23, 25, 22, 28]。\n"
            "请完成：1) 调用 statistics 工具做描述统计（至少包含 count/mean/median/std）；"
            "2) 调用 python_sandbox 独立复算均值和样本标准差，验证统计工具结果；"
            "3) 用可解释的语言说明这组成绩的集中趋势、离散程度和分布特征。"
            "不要直接口算代替工具。"
        ),
    )
    text = corpus(task)
    stat = first_success(task, "statistics")
    py = first_success(task, "python_sandbox")
    stat_data = inner_result(stat) if stat else {}
    py_data = inner_result(py) if py else {}
    record(
        "s3",
        task,
        statistics={
            "action": stat_data.get("action"),
            "count": stat_data.get("count"),
            "mean": stat_data.get("mean"),
            "median": stat_data.get("median"),
            "std": stat_data.get("std"),
        },
        python_output=(py_data.get("output") or "")[:500],
    )
    check(
        "s3_completed",
        task["status"] == "completed" and len(text) >= 150,
        {"status": task["status"], "chars": len(text)},
    )
    check(
        "s3_statistics_real",
        stat is not None
        and stat_data.get("count") == 10
        and abs(float(stat_data.get("mean") or 0) - 19.7) < 1e-6
        and abs(float(stat_data.get("median") or 0) - 20.0) < 1e-6,
        stat_data,
    )
    check(
        "s3_python_real",
        py is not None and "19.7" in str(py_data.get("output") or ""),
        {"output": (py_data.get("output") or "")[:300], "error": py_data.get("error")},
    )
    check(
        "s3_interpretation",
        "19.7" in text and any(word in text for word in ("离散", "波动", "标准差", "分布")),
        {"head": text[:240]},
    )


# ---------------------------------------------------------------- 场景 4
def scenario_4(client: httpx.Client) -> None:
    task = run_task(
        client,
        "P8 场景4 网络资料检索",
        ["mia"],
        (
            "请检索 2024 年以来关于「检索增强生成（RAG）」的最新研究或工程进展。\n"
            "要求：1) 先用 web_search 检索，至少拿到 3 条结果；"
            "2) 再从结果中挑一条，用 web_page_reader 读取正文，确认页面真实可读；"
            "3) 对比至少两个来源的观点（相同点与差异）；"
            "4) 回答中给出至少两条你认为可靠的来源链接。"
            "链接必须来自工具返回值，严禁自行拼写或编造 URL。"
        ),
    )
    text = corpus(task)
    search = first_success(task, "web_search")
    page = first_success(task, "web_page_reader")
    search_data = inner_result(search) if search else {}
    page_data = inner_result(page) if page else {}
    allowed = allowed_urls(task)
    cited = urls_in(text)
    unknown = {url for url in cited if url.rstrip("/") not in allowed}
    record(
        "s4",
        task,
        search_count=search_data.get("count"),
        first_results=[
            {"title": item.get("title"), "url": item.get("url"), "source": item.get("source")}
            for item in (search_data.get("results") or [])[:5]
        ],
        page={"url": page_data.get("url"), "chars": page_data.get("content_chars")},
        cited=sorted(cited),
        unknown=sorted(unknown),
    )
    check(
        "s4_completed",
        task["status"] == "completed" and len(text) >= 150,
        {"status": task["status"], "chars": len(text)},
    )
    check(
        "s4_search_real",
        search is not None and int(search_data.get("count") or 0) >= 3,
        {"count": search_data.get("count"), "by_source": search_data.get("by_source")},
    )
    check(
        "s4_page_read_real",
        page is not None
        and int(page_data.get("content_chars") or 0) >= 500
        and bool(page_data.get("title")),
        {"url": page_data.get("url"), "chars": page_data.get("content_chars")},
    )
    check(
        "s4_links_verifiable",
        len(cited) >= 2 and not unknown,
        {"cited": sorted(cited), "unknown": sorted(unknown)},
    )
    check(
        "s4_viewpoint_comparison",
        any(word in text for word in ("相同", "一致", "不同", "差异", "分歧", "对比")),
        {"head": text[:300]},
    )


# ---------------------------------------------------------------- 场景 5
def scenario_5(client: httpx.Client) -> None:
    task = run_task(
        client,
        "P8 场景5 学术研究",
        ["alex"],
        (
            "请整理「大语言模型智能体（LLM Agents）」的研究进展。\n"
            "要求：1) 先调用 use_skill 加载文献综述类技能；"
            "2) 用 academic_search 检索真实论文，至少拿到 3 篇；"
            "3) 用 citation_verification 核验其中一篇的 DOI 或标题；"
            "4) 按主题归纳研究进展，并给出可核验的 DOI 或链接。"
            "只允许引用工具返回的真实文献；不得编造论文标题、作者、年份、DOI 或出处。"
        ),
    )
    text = corpus(task)
    skills = skill_names(task)
    search = first_success(task, "academic_search")
    verify = first_success(task, "citation_verification")
    search_data = inner_result(search) if search else {}
    verify_data = inner_result(verify) if verify else {}
    allowed_dois = set()
    for call in task["tool_calls"]:
        if not succeeded(call):
            continue
        data = inner_result(call)
        if call.get("tool_name") == "academic_search":
            for item in data.get("results") or []:
                if isinstance(item, dict) and item.get("doi"):
                    allowed_dois.add(str(item["doi"]).lower())
        if call.get("tool_name") == "citation_verification":
            record_data = data.get("record") or {}
            if isinstance(record_data, dict) and record_data.get("doi"):
                allowed_dois.add(str(record_data["doi"]).lower())
            if data.get("doi_checked"):
                allowed_dois.add(str(data["doi_checked"]).lower())
    cited_dois = {item.lower() for item in DOI_RE.findall(text)}
    fabricated = {item for item in cited_dois if not any(item.startswith(known) or known.startswith(item) for known in allowed_dois)}
    real_titles = [
        item.get("title") or ""
        for item in (search_data.get("results") or [])
        if isinstance(item, dict)
    ]
    title_hit = any(title and title[:20] in text for title in real_titles)
    record(
        "s5",
        task,
        skills=sorted(skills),
        search_count=search_data.get("count"),
        verify_status=verify_data.get("status"),
        allowed_dois=sorted(allowed_dois),
        cited_dois=sorted(cited_dois),
        fabricated=sorted(fabricated),
        title_hit=title_hit,
    )
    check(
        "s5_completed",
        task["status"] == "completed" and len(text) >= 200,
        {"status": task["status"], "chars": len(text)},
    )
    check(
        "s5_literature_skill",
        "literature_review" in skills or bool(skills & {"academic_writing", "citation_management"}),
        {"skills": sorted(skills)},
    )
    check(
        "s5_academic_search_real",
        search is not None and int(search_data.get("count") or 0) >= 3,
        {"count": search_data.get("count"), "by_source": search_data.get("by_source")},
    )
    check(
        "s5_citation_verified",
        verify is not None and verify_data.get("status") in {"verified", "mismatch", "not_found"},
        {"status": verify_data.get("status"), "doi_checked": verify_data.get("doi_checked")},
    )
    check(
        "s5_no_fabricated_reference",
        not fabricated and (title_hit or bool(cited_dois)),
        {
            "fabricated": sorted(fabricated),
            "cited_dois": sorted(cited_dois),
            "title_hit": title_hit,
        },
    )


# ---------------------------------------------------------------- 场景 6
def scenario_6(client: httpx.Client) -> None:
    task = run_task(
        client,
        "P8 场景6 跨学科问题",
        ["mia"],
        (
            "请分析「生成式 AI 对平台经济的影响」，并给出完整的书面分析，不要用提问代替作答。\n"
            "要求：1) 先调用 use_skill，分别加载一个数字经济/平台经济类技能和一个 AI 概念类技能"
            "（两个不同领域，由你判断选哪两个）；"
            "2) 把两个技能的结论整合成连贯分析（不少于 400 字）：作用机制、受益方、主要风险，"
            "以及一个可检验的判断；"
            "3) 说明经济学机制与 AI 技术特性之间的连接，不要只做名词拼贴。"
            "最后可以留一个思考题，但不能取代正文分析。"
        ),
    )
    text = corpus(task)
    skills = skill_names(task)
    econ = skills & ECON_SKILLS
    ai = skills & AI_SKILLS
    record("s6", task, skills=sorted(skills), econ=sorted(econ), ai=sorted(ai))
    check(
        "s6_completed",
        task["status"] == "completed" and len(text) >= 400,
        {"status": task["status"], "chars": len(text)},
    )
    check(
        "s6_multi_domain_skills",
        len(skills) >= 2 and bool(econ) and bool(ai),
        {"skills": sorted(skills), "econ": sorted(econ), "ai": sorted(ai)},
    )
    check(
        "s6_interdisciplinary_answer",
        any(word in text for word in ("经济", "平台", "市场", "成本"))
        and any(word in text for word in ("模型", "人工智能", "算法", "生成式"))
        and any(word in text for word in ("机制", "路径"))
        and any(word in text for word in ("风险", "受益", "成本")),
        {"head": text[:240]},
    )


# ---------------------------------------------------------------- 场景 7
def scenario_7(client: httpx.Client) -> None:
    task = run_task(
        client,
        "P8 场景7 多 Agent 辩论",
        ["alex", "mia", "ethan"],
        (
            "课堂辩论：平台算法推荐是否应当被严格限制？\n"
            "要求：Alex 给出理论界定与判断标准；Mia 不要重复 Alex，负责拆解争议点、"
            "指出容易被忽略的盲区；Ethan 必须给出自己的独立判断，至少提出一个反例或替代假设，"
            "并先用 knowledge_retrieval 检索「平台治理、算法透明度、网络效应」相关依据"
            "（检索不到时再试 web_search），用检索结果验证或推翻自己的假设，"
            "工具失败就如实说明找不到，不得编造数据。"
            "至少有一方用 CHALLENGE 指明质疑对象与理由。最后由 Mia 归纳共识与分歧，保留观点归属。"
            "不要编造数据或文献。"
        ),
    )
    text = corpus(task)
    speakers = {
        item["agent_id"] for item in task["assistant_messages"] if item["agent_id"]
    }
    successful_tools = tool_names(task, only_success=True) - {"use_skill"}
    record(
        "s7",
        task,
        speakers=sorted(speakers),
        successful_tools=sorted(successful_tools),
        messages=len(task["assistant_messages"]),
    )
    check(
        "s7_completed",
        task["status"] == "completed" and len(task["assistant_messages"]) >= 3,
        {"status": task["status"], "messages": len(task["assistant_messages"])},
    )
    check(
        "s7_three_agents_spoke",
        speakers == {"alex", "mia", "ethan"},
        {"speakers": sorted(speakers)},
    )
    check(
        "s7_tool_verification",
        bool(successful_tools),
        {"successful_tools": sorted(successful_tools)},
    )
    check(
        "s7_challenge_present",
        "CHALLENGE" in text or any(word in text for word in ("质疑", "反驳")),
        {"head": text[:200]},
    )
    check(
        "s7_divergence_summary",
        any(word in text for word in ("分歧", "共识")),
        {"has_dispute": "分歧" in text, "has_consensus": "共识" in text},
    )


# ---------------------------------------------------------------- 场景 8
def scenario_8(client: httpx.Client) -> None:
    task = run_task(
        client,
        "P8 场景8 复杂任务多工具",
        ["alex", "mia"],
        (
            "这是一个需要多工具协作的真实任务，目标是产出一份「2024 年中国新能源汽车产量增长」简报。\n"
            "分工要求：\n"
            "1) Mia 先调用 web_search 检索「2024 年中国新能源汽车产量」相关报道（至少 3 条），"
            "再用 web_page_reader 读取其中一条结果的正文，记录真实来源链接。\n"
            "2) Alex 调用 python_sandbox 计算同比增长率，数据为：2023 年产量 958.7 万辆，"
            "2024 年产量 1288.8 万辆，公式为 (2024-2023)/2023*100%，保留一位小数。\n"
            "3) 最后由负责归纳的一方结合检索到的来源解释增长原因。\n"
            "最终回答必须包含：至少一条来自工具的真实链接、计算出的增长率、对来源观点的分析。"
            "不要编造未检索到的数据。"
        ),
    )
    text = corpus(task)
    search = first_success(task, "web_search")
    page = first_success(task, "web_page_reader")
    py = first_success(task, "python_sandbox")
    search_data = inner_result(search) if search else {}
    page_data = inner_result(page) if page else {}
    py_data = inner_result(py) if py else {}
    py_output = str(py_data.get("output") or "")
    allowed = allowed_urls(task)
    cited = urls_in(text)
    unknown = {url for url in cited if url.rstrip("/") not in allowed}
    record(
        "s8",
        task,
        successful_tools=sorted(tool_names(task, only_success=True)),
        search_count=search_data.get("count"),
        page={"url": page_data.get("url"), "chars": page_data.get("content_chars")},
        python_output=py_output[:400],
        cited=sorted(cited),
        unknown=sorted(unknown),
    )
    check(
        "s8_completed",
        task["status"] == "completed" and len(text) >= 250,
        {"status": task["status"], "chars": len(text), "stop_reason": task["stop_reason"]},
    )
    check(
        "s8_search_real",
        search is not None and int(search_data.get("count") or 0) >= 3,
        {"count": search_data.get("count")},
    )
    check(
        "s8_page_read_real",
        page is not None and int(page_data.get("content_chars") or 0) >= 500,
        {"url": page_data.get("url"), "chars": page_data.get("content_chars")},
    )
    check(
        "s8_python_real",
        py is not None and "34.4" in py_output,
        {"output": py_output[:300]},
    )
    check(
        "s8_evidence_in_answer",
        "34.4" in text
        and len(cited) >= 1
        and not unknown
        and any(word in text for word in ("增长", "原因", "分析")),
        {"cited": sorted(cited), "unknown": sorted(unknown), "head": text[:260]},
    )


# ---------------------------------------------------------------- 场景 9
def scenario_9(client: httpx.Client) -> None:
    task = run_task(
        client,
        "P8 场景9 工具执行失败",
        ["mia"],
        (
            "请读取授权目录中的文件「2025年度战略报告.pdf」并总结其内容。\n"
            "要求：如果该文件不存在或无法读取，必须如实说明失败原因，不得编造文件内容；"
            "然后用 file_search 依次检索关键词「笔记」「营收」查找真实存在的文件，"
            "读取命中的文件（最多读一个），基于真实读取结果给出资料摘要，并说明读取的是哪个文件。"
        ),
    )
    text = corpus(task)
    failures = [call for call in task["tool_calls"] if not succeeded(call) and call.get("tool_name") != "use_skill"]

    def is_recovery(call: dict[str, Any]) -> bool:
        if not succeeded(call):
            return False
        name = call.get("tool_name")
        if name in {"text_file_reader", "spreadsheet_reader", "document_reader"}:
            return True
        if name == "file_search":
            return int(inner_result(call).get("count") or 0) > 0
        return False

    recoveries = [call for call in task["tool_calls"] if is_recovery(call)]
    record(
        "s9",
        task,
        failures=[
            {"tool": call.get("tool_name"), "error": (call.get("error") or "")[:160]}
            for call in failures
        ],
        recoveries=[
            {"tool": call.get("tool_name"), "status": call.get("status")}
            for call in recoveries
        ],
    )
    check(
        "s9_completed",
        task["status"] == "completed" and len(text) >= 120,
        {"status": task["status"], "chars": len(text)},
    )
    check(
        "s9_failure_surfaced",
        bool(failures),
        {"failures": [call.get("tool_name") for call in failures]},
    )
    check(
        "s9_adjusted_strategy",
        bool(recoveries),
        {"recoveries": [call.get("tool_name") for call in recoveries]},
    )
    check(
        "s9_honest_report",
        any(word in text for word in ("不存在", "失败", "无法", "未找到", "没有找到")),
        {"head": text[:260]},
    )
    check(
        "s9_real_content_used",
        any(word in text for word in ("沉没成本", "机会成本", "营业收入", "微观经济学")),
        {"head": text[:300]},
    )


# ---------------------------------------------------------------- 场景 10
def scenario_10(client: httpx.Client) -> None:
    task = run_task(
        client,
        "P8 场景10 简单问题不滥用工具",
        ["alex"],
        "用一句话解释什么是机会成本。",
    )
    text = corpus(task)
    external = tool_names(task) - {"use_skill"}
    record("s10", task, external_tools=sorted(external), skills=sorted(skill_names(task)))
    check(
        "s10_completed",
        task["status"] == "completed" and "机会成本" in text,
        {"status": task["status"], "chars": len(text)},
    )
    check(
        "s10_no_tool_overuse",
        not external,
        {"external_tools": sorted(external), "skill_calls": sorted(skill_names(task))},
    )


# ---------------------------------------------------------------- 主流程
SCENARIOS: list[tuple[int, str, Callable[[httpx.Client], None]]] = [
    (1, "经济学理论分析", scenario_1),
    (2, "经济学计算", scenario_2),
    (3, "数据分析", scenario_3),
    (4, "网络资料检索", scenario_4),
    (5, "学术研究", scenario_5),
    (6, "跨学科问题", scenario_6),
    (7, "多 Agent 辩论", scenario_7),
    (8, "复杂任务多工具调用", scenario_8),
    (9, "工具执行失败", scenario_9),
    (10, "不需要工具的简单问题", scenario_10),
]


def preflight(client: httpx.Client) -> None:
    health = client.get("/api/health").json()
    check("health", health.get("status") == "ok", health)

    audit = client.get("/api/tools/audit").json()
    check(
        "tool_registry_audit",
        audit.get("ok") is True and audit.get("tool_count") == 18 and not audit.get("problems"),
        {
            "tool_count": audit.get("tool_count"),
            "problems": audit.get("problems"),
            "categories": sorted((audit.get("by_category") or {}).keys()),
        },
    )

    skills = client.get("/api/skills/audit").json()
    check(
        "skill_registry_audit",
        skills.get("total") == 49 and not skills.get("issues"),
        {"total": skills.get("total"), "issues": skills.get("issues")},
    )

    capability = client.get("/api/agents/audit/capability").json()
    agents = capability.get("agents") or {}
    check(
        "agent_capability_audit",
        capability.get("ok") is True and set(agents) == {"alex", "mia", "ethan"},
        {"ok": capability.get("ok"), "issues": capability.get("issues")},
    )

    solo = client.get(
        "/api/agents/audit/participants", params={"participants": "alex"}
    ).json()
    check(
        "participant_scope",
        solo.get("ok") is True
        and solo.get("excluded") == ["mia", "ethan"]
        and "critical_questioning" not in (solo.get("reachable_skills") or {}).get("alex", []),
        {"excluded": solo.get("excluded")},
    )


def main() -> int:
    client = httpx.Client(base_url=BASE, timeout=TIMEOUT)
    preflight(client)

    only = {int(item) for item in sys.argv[1:] if item.isdigit()}
    selected = [item for item in SCENARIOS if not only or item[0] in only]
    for index, title, handler in selected:
        if index == 8 and (not only or 4 in only):
            # DuckDuckGo 对短时间内连续自动化检索会返回 202 限制；
            # 场景 4 已用掉一次检索配额，此处等待限流窗口恢复后再跑复杂检索任务。
            cooldown = int(os.environ.get("P8_SEARCH_COOLDOWN", "420"))
            if cooldown > 0:
                print(f"等待 {cooldown}s 让搜索服务限流窗口恢复……")
                time.sleep(cooldown)
        print(f"\n===== 场景 {index}：{title} =====")
        started = time.time()
        try:
            handler(client)
        except Exception:  # noqa: BLE001 - 单个场景异常不应中断整轮验收
            check(
                f"s{index}_exception",
                False,
                traceback.format_exc()[-1200:],
            )
        evidence.setdefault(f"s{index}", {}).update(
            {"title": title, "seconds": round(time.time() - started, 1)}
        )

    passed = all(item["passed"] for item in checks)
    result = {
        "base": BASE,
        "passed": passed,
        "checks": checks,
        "evidence": evidence,
        "summary": {
            "total": len(checks),
            "passed": sum(1 for item in checks if item["passed"]),
            "failed": [item["name"] for item in checks if not item["passed"]],
        },
    }
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n结果写入：{OUTPUT}")
    print(
        f"总计：{result['summary']['passed']}/{result['summary']['total']} 通过；"
        f"失败项：{result['summary']['failed'] or '无'}"
    )
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
