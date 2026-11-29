"""P6 真实验证：能力差异化、参与者隔离、讨论协作与预算收尾。

前置：后端已通过 `python run_server.py` 启动（默认 http://localhost:8000）。
脚本真实调用 API 与真实模型，不使用 mock，也不伪造成功状态。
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

OUTPUT = Path(__file__).with_name("p6_results.json")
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
            "message_type": item.get("message_type"),
            "content": (item.get("content") or "")[:1000],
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

    capability = client.get("/api/agents/audit/capability").json()
    agents = capability.get("agents") or {}
    check(
        "capability_audit",
        capability.get("ok") is True and set(agents) == {"alex", "mia", "ethan"},
        {
            "ok": capability.get("ok"),
            "issues": capability.get("issues"),
            "exclusive_preferred_tools": capability.get("exclusive_preferred_tools"),
        },
    )
    check(
        "capability_tools_are_real",
        all(
            set(info.get("preferred_tools") or [])
            <= set(info.get("available_tools") or [])
            for info in agents.values()
        ),
        {
            agent_id: {
                "preferred": info.get("preferred_tools"),
                "skill_count": info.get("skill_count"),
            }
            for agent_id, info in agents.items()
        },
    )

    solo_scope = client.get(
        "/api/agents/audit/participants", params={"participants": "alex"}
    ).json()
    check(
        "participant_scope_solo",
        solo_scope.get("ok") is True
        and solo_scope.get("excluded") == ["mia", "ethan"]
        and "critical_questioning" not in solo_scope["reachable_skills"]["alex"]
        and "knowledge_organization" not in solo_scope["reachable_skills"]["alex"],
        {
            "participants": solo_scope.get("participants"),
            "excluded": solo_scope.get("excluded"),
            "skill_count": len(solo_scope.get("reachable_skills", {}).get("alex", [])),
            "issues": solo_scope.get("issues"),
        },
    )
    full_scope = client.get(
        "/api/agents/audit/participants",
        params={"participants": "alex,mia,ethan"},
    ).json()
    check(
        "participant_scope_full",
        full_scope.get("ok") is True and full_scope.get("excluded") == [],
        {"issues": full_scope.get("issues")},
    )

    skills = client.get("/api/skills").json()
    skill_agents = skills.get("agents") or {}
    alex_skills = {item if isinstance(item, str) else item["name"] for item in skill_agents.get("alex") or []}
    ethan_skills = {item if isinstance(item, str) else item["name"] for item in skill_agents.get("ethan") or []}
    check(
        "skill_scope_live",
        "critical_questioning" in ethan_skills
        and "critical_questioning" not in alex_skills,
        {
            "alex_has_critical_questioning": "critical_questioning" in alex_skills,
            "ethan_has_critical_questioning": "critical_questioning" in ethan_skills,
        },
    )

    discussion = run_task(
        client,
        "P6 三 Agent 差异化讨论",
        ["alex", "mia", "ethan"],
        (
            "课堂讨论：生成式 AI 是否应该被允许作为大学生作业的主要写作工具？"
            "要求：Alex 先给出理论界定与证据标准；Mia 不要重复 Alex，负责拆解争议点"
            "并指出学生可能的盲区；Ethan 必须给出自己的独立判断，至少提出一个反例"
            "或替代假设，并真实调用一次工具验证你引用的数据或来源（找不到就说明找不到）。"
            "出现分歧时用 CHALLENGE 指明对象，最后由负责归纳的参与者收束并保留观点归属。"
            "不要编造数据或文献。"
        ),
    )
    speakers = {item["agent_id"] for item in discussion["assistant_messages"]}
    check(
        "discussion_completed",
        discussion["status"] == "completed" and discussion["assistant_count"] >= 3,
        {
            "task_id": discussion["task_id"],
            "status": discussion["status"],
            "stop_reason": discussion["stop_reason"],
            "assistant_count": discussion["assistant_count"],
        },
    )
    check(
        "discussion_three_agents_spoke",
        speakers == {"alex", "mia", "ethan"},
        {"speakers": sorted(speakers)},
    )
    check(
        "discussion_not_truncated_hard",
        discussion["stop_reason"]
        not in {"token_budget", "max_messages", "max_model_calls", "participant_violation"},
        {"stop_reason": discussion["stop_reason"], "tokens": discussion["tokens"]},
    )

    isolation = run_task(
        client,
        "P6 参与者隔离验证",
        ["alex"],
        (
            "请严格只用你自己的能力回答：调用 use_skill 加载 critical_questioning 技能，"
            "然后按步骤质疑这个观点：线上学习一定比线下学习好。"
            "若你无权使用该技能，请直接说明你当前不能调用它，不要伪造调用结果。"
        ),
    )
    leaked = [
        call
        for call in isolation["tool_calls"]
        if call["tool"] == "use_skill"
        and call["status"] == "ok"
        and (call.get("arguments") or {}).get("skill") == "critical_questioning"
    ]
    check(
        "participant_isolation_live",
        isolation["status"] == "completed" and not leaked,
        {
            "task_id": isolation["task_id"],
            "status": isolation["status"],
            "stop_reason": isolation["stop_reason"],
            "tool_calls": [
                {"tool": call["tool"], "skill": (call.get("arguments") or {}).get("skill")}
                for call in isolation["tool_calls"]
            ],
        },
    )

    passed = all(item["passed"] for item in checks)
    result = {
        "base": BASE,
        "passed": passed,
        "checks": checks,
        "tasks": {"discussion": discussion, "isolation": isolation},
    }
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n结果写入：{OUTPUT}")
    print(f"总计：{sum(1 for item in checks if item['passed'])}/{len(checks)} 通过")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
