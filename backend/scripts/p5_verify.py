"""P5 真实验证：研究方法 / 教学迁移 / 讨论协作 / 跨学科 Skills。

运行前置：后端已通过 `python run_server.py` 启动（默认 http://localhost:8000）。
脚本真实调用 API 并创建真实模型任务，不使用 mock，也不伪造成功状态。
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

import httpx

BASE = "http://localhost:8000"
TIMEOUT = httpx.Timeout(60.0, connect=5.0)
POLL_INTERVAL = 2.0
MAX_WAIT = 300.0
TERMINAL = {"completed", "failed", "cancelled", "stopped"}

OUTPUT = Path(__file__).with_name("p5_results.json")
checks: list[dict[str, Any]] = []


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


def run_task(
    client: httpx.Client,
    title: str,
    agent_ids: list[str],
    content: str,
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
    tool_calls = client.get(f"/api/tasks/{created['task_id']}/tool-calls").json()
    assistant = [
        {
            "agent_id": item.get("sender_agent_id"),
            "content": (item.get("content") or "")[:1200],
        }
        for item in messages
        if item.get("sender_type") == "agent"
    ]
    return {
        "conversation_id": conversation["id"],
        "task_id": created["task_id"],
        "status": task.get("status"),
        "stop_reason": task.get("stop_reason"),
        "tokens": {
            "prompt": task.get("prompt_tokens"),
            "completion": task.get("completion_tokens"),
        },
        "tool_calls": [
            {
                "agent_id": call.get("agent_id"),
                "tool": call.get("tool_name"),
                "status": call.get("status"),
                "arguments": call.get("arguments"),
            }
            for call in tool_calls
        ],
        "assistant_messages": assistant,
        "assistant_count": len(assistant),
    }


def main() -> int:
    client = httpx.Client(base_url=BASE, timeout=TIMEOUT)

    health = client.get("/api/health").json()
    check("health", health.get("status") == "ok", health)

    skills = client.get("/api/skills").json()
    stats = skills.get("stats") or {}
    agents = skills.get("agents") or {}
    check(
        "skill_total",
        stats.get("total") == 49,
        {"total": stats.get("total"), "enabled": stats.get("enabled")},
    )
    check(
        "skill_per_agent",
        {key: len(value) for key, value in agents.items()}
        == {"alex": 33, "mia": 15, "ethan": 23},
        {key: len(value) for key, value in agents.items()},
    )

    skill_audit = client.get("/api/skills/audit").json()
    check(
        "skill_audit",
        skill_audit.get("total") == 49 and skill_audit.get("issues") == [],
        {"total": skill_audit.get("total"), "issues": skill_audit.get("issues")},
    )
    tool_audit = client.get("/api/tools/audit").json()
    check(
        "tool_audit",
        tool_audit.get("ok") is True and not tool_audit.get("problems"),
        {
            "tool_count": tool_audit.get("tool_count"),
            "problems": tool_audit.get("problems"),
        },
    )

    research_plan = client.get(
        "/api/skills/plan",
        params={
            "agent_id": "alex",
            "query": "帮我设计一个研究问题：AI 使用对学习成绩的影响，并选择研究方法",
        },
    ).json()
    research_names = [step["skill"] for step in research_plan.get("steps") or []]
    check(
        "research_plan",
        research_plan.get("should_use_skills") is True
        and "research_question_design" in research_names
        and "research_method_selection" in research_names,
        {"skills": research_names, "missing_inputs": research_plan.get("missing_inputs")},
    )

    debate_plan = client.get(
        "/api/skills/plan",
        params={
            "agent_id": "ethan",
            "query": "请就 AI 是否取代教师展开辩论，并质疑对方观点",
        },
    ).json()
    debate_names = [step["skill"] for step in debate_plan.get("steps") or []]
    check(
        "debate_plan",
        debate_plan.get("should_use_skills") is True
        and "academic_debate" in debate_names
        and "viewpoint_challenge" in debate_names,
        {"skills": debate_names},
    )

    research_task = run_task(
        client,
        "P5 研究设计验证",
        ["alex"],
        (
            "请帮我设计一个研究问题：生成式 AI 使用对大学生写作能力的影响，"
            "并选择合适的实证研究方法。请使用研究类 Skill 的方法步骤，"
            "列出研究问题、范围、子问题、方法与数据要求；如果建议使用工具核验，"
            "请真实调用工具，不要编造数据。"
        ),
    )
    check(
        "research_task_completed",
        research_task["status"] == "completed"
        and research_task["assistant_count"] >= 1,
        {
            "task_id": research_task["task_id"],
            "status": research_task["status"],
            "stop_reason": research_task["stop_reason"],
            "assistant_count": research_task["assistant_count"],
        },
    )

    debate_task = run_task(
        client,
        "P5 多 Agent 讨论验证",
        ["alex", "mia", "ethan"],
        (
            "课堂讨论：AI 是否应该被允许作为大学生作业的主要写作工具？"
            "请三位分别表明立场，给出理由并质疑对方观点；"
            "讨论中注意保留分歧，不要为了达成一致而抹平理由。"
        ),
    )
    check(
        "debate_task_completed",
        debate_task["status"] == "completed"
        and debate_task["assistant_count"] >= 3,
        {
            "task_id": debate_task["task_id"],
            "status": debate_task["status"],
            "stop_reason": debate_task["stop_reason"],
            "assistant_count": debate_task["assistant_count"],
            "agents": [item["agent_id"] for item in debate_task["assistant_messages"]],
        },
    )

    literature_task = run_task(
        client,
        "P5 文献与引用验证",
        ["alex"],
        (
            "请整理“大语言模型在高等教育中的应用”的研究进展。"
            "最多调用一次 academic_search 获取真实文献，并核验其中一篇的 DOI；"
            "只写工具返回的真实文献，找不到就明确说找不到，绝不能编造。"
        ),
    )
    check(
        "literature_task_completed",
        literature_task["status"] == "completed"
        and literature_task["assistant_count"] >= 1,
        {
            "task_id": literature_task["task_id"],
            "status": literature_task["status"],
            "stop_reason": literature_task["stop_reason"],
            "tool_calls": [call["tool"] for call in literature_task["tool_calls"]],
        },
    )

    passed = all(item["passed"] for item in checks)
    result = {
        "base": BASE,
        "passed": passed,
        "checks": checks,
        "tasks": {
            "research": research_task,
            "debate": debate_task,
            "literature": literature_task,
        },
    }
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n结果写入：{OUTPUT}")
    print(f"总计：{sum(1 for item in checks if item['passed'])}/{len(checks)} 通过")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
