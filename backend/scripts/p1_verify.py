"""P1 真实验证：Skill 注册/发现/加载/规划/执行契约/机器校验。

运行前置：后端已通过 `python run_server.py` 启动在 127.0.0.1:8000。
本脚本会真实调用 API，并创建一个真实模型任务验证 use_skill 链路，
不使用 mock，也不伪造成功状态。
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

import httpx

BASE = "http://127.0.0.1:8000"
TIMEOUT = httpx.Timeout(30.0, connect=5.0)
TERMINAL = {"completed", "failed", "cancelled", "stopped"}

CONCEPT_INPUT = {"concept": "边际成本"}
VALID_RESULT = {
    "definition": "边际成本是每增加一单位产量所增加的总成本，等于总成本对产量的导数。",
    "boundaries": ["短期产能固定时最常用", "长期需考虑全部要素调整"],
    "confusions": ["平均成本是总成本除以产量，不能替代边际成本"],
}
INVALID_RESULT = {"definition": "太短"}

checks: list[dict[str, Any]] = []


def check(name: str, passed: bool, detail: Any) -> None:
    checks.append({"name": name, "passed": bool(passed), "detail": detail})
    print(f"[{'PASS' if passed else 'FAIL'}] {name}: {detail}")


def main() -> int:
    client = httpx.Client(base_url=BASE, timeout=TIMEOUT)

    health = client.get("/api/health")
    check("health", health.status_code == 200, health.json())

    audit = client.get("/api/skills/audit").json()
    check(
        "skill_audit",
        audit.get("total") == 18 and audit.get("issues") == [],
        {"total": audit.get("total"), "issues": audit.get("issues")},
    )

    plan = client.get(
        "/api/skills/plan",
        params={
            "agent_id": "alex",
            "query": "请解释什么是边际成本，检查论证逻辑是否成立，并核验数据是否真实",
        },
    ).json()
    check(
        "skill_plan_multi",
        plan.get("should_use_skills") is True and len(plan.get("steps") or []) >= 2,
        {
            "steps": [
                {"skill": step["skill"], "order": step["order"], "reason": step["reason"]}
                for step in plan.get("steps") or []
            ],
            "missing_inputs": plan.get("missing_inputs"),
        },
    )

    loaded = client.get(
        "/api/skills/concept_explanation", params={"agent_id": "alex"}
    ).json()
    check(
        "skill_loader_contract",
        loaded.get("status") == "methodology_ready"
        and len(loaded.get("steps") or []) >= 4
        and loaded.get("evaluation_contract", {}).get("required_fields"),
        {
            "status": loaded.get("status"),
            "steps": len(loaded.get("steps") or []),
            "required_fields": loaded.get("evaluation_contract", {}).get(
                "required_fields"
            ),
        },
    )

    invalid = client.post(
        "/api/skills/concept_explanation/evaluate",
        json={"agent_id": "alex", "input": CONCEPT_INPUT, "result": INVALID_RESULT},
    ).json()
    check(
        "evaluator_rejects_invalid",
        invalid.get("evaluation", {}).get("status") == "failed",
        invalid.get("evaluation"),
    )

    valid = client.post(
        "/api/skills/concept_explanation/evaluate",
        json={"agent_id": "alex", "input": CONCEPT_INPUT, "result": VALID_RESULT},
    ).json()
    check(
        "evaluator_accepts_valid",
        valid.get("evaluation", {}).get("status") == "passed",
        valid.get("evaluation"),
    )

    conversation = client.post(
        "/api/conversations",
        json={"title": "P1 Skill 真实验证", "selected_agent_ids": ["alex"]},
    ).json()
    prompt = (
        "请严格按以下流程完成任务，不要省略步骤：\n"
        "1) 调用 use_skill，skill=concept_explanation，"
        "input={\"concept\":\"边际成本\"}，先加载方法论；\n"
        "2) 再次调用 use_skill，skill 与 input 同上，并传入 result："
        "definition 用 30-60 字，boundaries 写 2 条短句，"
        "confusions 写 1 条短句；不要添加 schema 之外的字段；\n"
        "3) 如果校验返回 issues，按提示修复后重试；\n"
        "4) 最后用一句话说明校验状态。"
    )
    sent = client.post(
        f"/api/conversations/{conversation['id']}/messages",
        json={"content": prompt},
    )
    if sent.status_code != 202:
        check("model_task_created", False, sent.text)
        return _finish()
    task_id = sent.json()["task_id"]
    check("model_task_created", True, {"task_id": task_id})

    task: dict[str, Any] = {}
    deadline = time.time() + 120
    while time.time() < deadline:
        task = client.get(f"/api/tasks/{task_id}").json()
        if task.get("status") in TERMINAL:
            break
        time.sleep(2)
    check(
        "model_task_completed",
        task.get("status") == "completed",
        {
            "status": task.get("status"),
            "model_calls": task.get("model_calls"),
            "turn_count": task.get("turn_count"),
        },
    )

    calls = client.get(f"/api/tasks/{task_id}/tool-calls").json()
    skill_calls = [call for call in calls if call.get("tool_name") == "use_skill"]
    check("model_used_skill", bool(skill_calls), {"count": len(skill_calls)})

    def inner(call: dict[str, Any]) -> dict[str, Any]:
        outer = call.get("result")
        if isinstance(outer, dict) and isinstance(outer.get("result"), dict):
            return outer["result"]
        return outer if isinstance(outer, dict) else {}

    evaluated = [call for call in skill_calls if inner(call).get("evaluation")]
    statuses = [inner(call).get("status") for call in evaluated]
    check(
        "model_submitted_structured_result",
        bool(evaluated)
        and all(status in {"passed", "failed", "incomplete"} for status in statuses),
        {
            "statuses": statuses,
            "issues": [inner(call).get("evaluation", {}).get("issues") for call in evaluated],
        },
    )

    honest_no_fake_success = all(
        not (
            inner(call).get("status") == "methodology_ready"
            and inner(call).get("evaluation")
        )
        for call in skill_calls
    )
    check(
        "no_fake_success",
        honest_no_fake_success,
        {
            "raw_statuses": [inner(call).get("status") for call in skill_calls],
            "call_statuses": [call.get("status") for call in skill_calls],
        },
    )

    messages = client.get(f"/api/conversations/{conversation['id']}/messages").json()
    assistant = [
        message
        for message in messages
        if message.get("sender_type") == "agent"
        and message.get("sender_agent_id") == "alex"
    ]
    check(
        "model_final_answer",
        bool(assistant) and bool(assistant[-1].get("content", "").strip()),
        {"chars": len(assistant[-1]["content"]) if assistant else 0},
    )

    return _finish()


def _finish() -> int:
    output = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "base": BASE,
        "checks": checks,
        "passed": sum(1 for item in checks if item["passed"]),
        "total": len(checks),
    }
    path = Path(__file__).with_name("p1_results.json")
    path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n结果已写入：{path}")
    print(f"通过：{output['passed']}/{output['total']}")
    return 0 if output["passed"] == output["total"] else 1


if __name__ == "__main__":
    sys.exit(main())
