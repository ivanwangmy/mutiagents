"""P0 阶段真实验收：原生 Function Calling、多工具批执行、预算与编码修复。

直接调用运行中的后端与真实 DeepSeek 模型，不使用任何模拟结果。
运行：
    .\\.venv\\Scripts\\python.exe scripts/p0_verify.py
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

import httpx

BASE_URL = "http://127.0.0.1:8000"
OUT_PATH = Path(__file__).resolve().parent / "p0_results.json"
TERMINAL = {"completed", "failed", "stopped"}


def create_conversation(client: httpx.Client, agents: list[str], title: str) -> str:
    response = client.post(
        "/api/conversations", json={"title": title, "selected_agent_ids": agents}
    )
    response.raise_for_status()
    return response.json()["id"]


def send_and_wait(
    client: httpx.Client,
    conversation_id: str,
    content: str,
    timeout_seconds: int = 240,
) -> dict[str, Any]:
    response = client.post(
        f"/api/conversations/{conversation_id}/messages", json={"content": content}
    )
    response.raise_for_status()
    task_id = response.json()["task_id"]
    started = time.time()
    task: dict[str, Any] = {}
    while time.time() - started < timeout_seconds:
        task = client.get(f"/api/tasks/{task_id}").json()
        if task.get("status") in TERMINAL:
            break
        time.sleep(1.2)
    messages = client.get(f"/api/conversations/{conversation_id}/messages").json()
    tool_calls = client.get(f"/api/tasks/{task_id}/tool-calls").json()
    usage = client.get(f"/api/tasks/{task_id}/usage").json()
    agent_messages = [m for m in messages if m.get("sender_type") == "agent"]
    return {
        "task_id": task_id,
        "task": task,
        "messages": agent_messages,
        "tool_calls": tool_calls,
        "usage": usage,
        "elapsed_seconds": round(time.time() - started, 2),
    }


def tool_names(result: dict[str, Any]) -> list[str]:
    return [item.get("tool_name") for item in result.get("tool_calls") or []]


def ok_tools(result: dict[str, Any]) -> list[str]:
    return [
        item.get("tool_name")
        for item in result.get("tool_calls") or []
        if item.get("status") == "success"
    ]


def answer(result: dict[str, Any]) -> str:
    if not result["messages"]:
        return ""
    return result["messages"][-1]["content"]


def read_events(client: httpx.Client, conversation_id: str, task_id: str) -> list[dict]:
    events: list[dict] = []
    try:
        with client.stream(
            "GET",
            f"/api/conversations/{conversation_id}/events",
            params={"task_id": task_id, "last_event_id": 0},
            timeout=20,
        ) as response:
            event_type = None
            data_lines: list[str] = []
            for line in response.iter_lines():
                if line.startswith("event:"):
                    event_type = line.split(":", 1)[1].strip()
                elif line.startswith("data:"):
                    data_lines.append(line.split(":", 1)[1].strip())
                elif line == "":
                    if event_type and data_lines:
                        try:
                            payload = json.loads("\n".join(data_lines))
                        except json.JSONDecodeError:
                            payload = {"raw": "\n".join(data_lines)}
                        events.append(
                            {
                                "event_type": payload.get("event_type") or event_type,
                                "agent_id": payload.get("agent_id"),
                                "payload": payload.get("payload") or {},
                            }
                        )
                    event_type = None
                    data_lines = []
    except Exception as exc:  # noqa: BLE001
        events.append({"event_type": "read_error", "error": str(exc)})
    return events


def stream_single_agent(
    client: httpx.Client, conversation_id: str, content: str
) -> dict[str, Any]:
    tokens: list[str] = []
    done: dict[str, Any] = {}
    event_type = None
    data_lines: list[str] = []
    started = time.time()
    with client.stream(
        "POST",
        f"/api/conversations/{conversation_id}/messages/stream",
        json={"content": content},
        timeout=180,
    ) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if line.startswith("event:"):
                event_type = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data_lines.append(line.split(":", 1)[1].strip())
            elif line == "":
                if event_type and data_lines:
                    payload = json.loads("\n".join(data_lines))
                    if event_type == "token":
                        tokens.append(payload.get("text") or "")
                    elif event_type == "done":
                        done = payload
                event_type = None
                data_lines = []
    return {
        "content": "".join(tokens),
        "done": done,
        "elapsed_seconds": round(time.time() - started, 2),
    }


def index_of(events: list[dict], event_type: str) -> list[int]:
    return [idx for idx, item in enumerate(events) if item["event_type"] == event_type]


def native_call_events(events: list[dict]) -> list[dict]:
    return [
        item
        for item in events
        if item["event_type"] == "agent_tool_call"
        and (item.get("payload") or {}).get("mode") == "native"
    ]


def main() -> None:
    client = httpx.Client(base_url=BASE_URL, timeout=300)
    health = client.get("/api/health").json()
    results: dict[str, Any] = {"health": health, "tests": {}}

    # 测试 1：单 Agent 同一轮多工具批执行
    conv = create_conversation(client, ["alex"], "P0-1 多工具批执行")
    r1 = send_and_wait(
        client,
        conv,
        "请在同一轮里调用工具完成三件事，不要逐步询问："
        "①计算 1876×2947；②计算 987654×321；③获取当前时间。"
        "请尽量并行调用这几个互不依赖的工具，然后汇总结果。",
    )
    events1 = read_events(client, conv, r1["task_id"])
    native_events = native_call_events(events1)
    starts = index_of(events1, "agent_tool_call")
    completions = index_of(events1, "tool_call_completed") + index_of(
        events1, "tool_call_failed"
    )
    text1 = answer(r1).replace(",", "").replace("，", "")
    results["tests"]["1_multi_tool_batch"] = {
        "input": "三件独立任务：两次计算 + 当前时间",
        "tool_calls": tool_names(r1),
        "ok_tools": ok_tools(r1),
        "agent_tool_calls": [
            {
                "tool": item["payload"].get("tool"),
                "mode": item["payload"].get("mode"),
                "call_id": item["payload"].get("call_id"),
            }
            for item in native_events
        ],
        "answer": answer(r1),
        "usage": r1["usage"],
        "seconds": r1["elapsed_seconds"],
        "pass": ok_tools(r1).count("calculator") >= 2
        and "datetime" in ok_tools(r1)
        and "5528572" in text1
        and "317036934" in text1
        and len(native_events) >= 3
        and bool(starts)
        and bool(completions)
        and max(starts) < min(completions),
    }

    # 测试 2：流式路径多工具调用
    conv = create_conversation(client, ["ethan"], "P0-2 流式多工具")
    streamed = stream_single_agent(
        client,
        conv,
        "请计算 111×222 和 333×444，两个都必须用计算器，并给出结果。",
    )
    stream_text = (streamed["content"] or "").replace(",", "").replace("，", "")
    results["tests"]["2_streaming_multi_tool"] = {
        "input": "111×222 与 333×444（流式）",
        "content": streamed["content"],
        "done": streamed["done"],
        "seconds": streamed["elapsed_seconds"],
        "pass": "24642" in stream_text
        and "147852" in stream_text
        and int(streamed["done"].get("tool_rounds") or 0) >= 1
        and bool(streamed["done"].get("tool_calls")),
    }

    # 测试 3：多 Agent 回合使用原生 Function Calling
    conv = create_conversation(client, ["alex", "ethan"], "P0-3 多 Agent 原生工具")
    r3 = send_and_wait(
        client,
        conv,
        "请两位各自使用 calculator 工具验证 4821×37 的结果，再结合结果讨论口算风险。"
        "必须真实调用工具，不要直接口算。",
        timeout_seconds=300,
    )
    events3 = read_events(client, conv, r3["task_id"])
    native3 = native_call_events(events3)
    decision3 = [
        item
        for item in events3
        if item["event_type"] == "agent_tool_call"
        and (item.get("payload") or {}).get("mode") == "decision"
    ]
    results["tests"]["3_multi_agent_native"] = {
        "input": "两位 Agent 用 calculator 验证 4821×37",
        "tool_calls": tool_names(r3),
        "ok_tools": ok_tools(r3),
        "native_events": [
            {"agent": item.get("agent_id"), "tool": item["payload"].get("tool")}
            for item in native3
        ],
        "decision_events": len(decision3),
        "messages": [
            {"agent": m.get("sender_agent_id"), "content": m.get("content")}
            for m in r3["messages"]
        ],
        "usage": r3["usage"],
        "seconds": r3["elapsed_seconds"],
        "pass": r3["task"].get("status") == "completed"
        and "calculator" in ok_tools(r3)
        and len(native3) >= 1
        and "178377" in answer(r3).replace(",", "").replace("，", ""),
    }

    # 测试 4：Windows 沙箱中文错误信息
    conv = create_conversation(client, ["alex"], "P0-4 沙箱中文编码")
    r4 = send_and_wait(
        client,
        conv,
        "请使用 Python 沙箱执行这段代码：raise ValueError('中文错误：参数不合法')，"
        "然后把真实错误信息原样告诉我，不要编造成功。",
    )
    text4 = answer(r4)
    results["tests"]["4_sandbox_utf8"] = {
        "input": "raise ValueError('中文错误：参数不合法')",
        "tool_calls": tool_names(r4),
        "tool_results": r4["tool_calls"],
        "answer": text4,
        "seconds": r4["elapsed_seconds"],
        "pass": "python_sandbox" in tool_names(r4)
        and "中文错误" in text4
        and not re.search(r"锟|�", text4),
    }

    OUT_PATH.write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    for name, payload in results["tests"].items():
        print(f"{name}: {'PASS' if payload.get('pass') else 'FAIL'}")
    print(f"saved: {OUT_PATH}")


if __name__ == "__main__":
    main()
