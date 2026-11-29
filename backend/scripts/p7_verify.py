"""P7 真实验证：知识库检索、文件读取/搜索、文档导出与越权拒绝。

前置：后端已通过 `python run_server.py` 启动（默认 http://localhost:8000）。
脚本真实调用 API 与真实模型，不使用 mock，不伪造成功状态。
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
MAX_WAIT = 420.0
TERMINAL = {"completed", "failed", "cancelled", "stopped"}
BACKEND = Path(__file__).resolve().parents[1]
EXPORT_DIR = BACKEND / "data" / "user_files" / "exports"

OUTPUT = Path(__file__).with_name("p7_results.json")
checks: list[dict[str, Any]] = []

FILE_TOOLS = {
    "knowledge_retrieval",
    "text_file_reader",
    "pdf_reader",
    "document_reader",
    "spreadsheet_reader",
    "file_search",
    "document_export",
}

# 验证用示例文件：仅在缺失时写入，不覆盖用户已有文件
FIXTURES = {
    "示例企业营收_2021_2025.csv": (
        "年份,营业收入_亿元,同比增长率,员工人数\n"
        "2021,120.5,0.083,860\n"
        "2022,138.2,0.147,910\n"
        "2023,151.0,0.093,975\n"
        "2024,176.4,0.168,1040\n"
        "2025,198.7,0.126,1105\n"
    ),
    "课程笔记_微观经济学.md": (
        "# 微观经济学第 6 讲课堂笔记\n\n"
        "## 易错点\n\n"
        "1. 沉没成本不影响边际决策。\n"
        "2. 平均成本下降不代表边际成本一定下降。\n"
        "3. 短期停产条件是价格低于平均可变成本。\n\n"
        "## 课后思考\n\n为什么机会成本有时高于会计成本？\n"
    ),
}


def ensure_fixtures() -> None:
    root = BACKEND / "data" / "user_files"
    root.mkdir(parents=True, exist_ok=True)
    for name, content in FIXTURES.items():
        target = root / name
        if not target.exists():
            target.write_text(content, encoding="utf-8")


def check(name: str, passed: bool, detail: Any) -> None:
    checks.append({"name": name, "passed": bool(passed), "detail": detail})
    print(f"[{'PASS' if passed else 'FAIL'}] {name}: {detail}")


def succeeded(call: dict[str, Any]) -> bool:
    return call.get("status") in {"ok", "success"}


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
    return result if isinstance(result, dict) else payload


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
                "content": item.get("content") or "",
            }
            for item in messages
            if item.get("sender_type") == "agent"
        ],
    }


def main() -> int:
    ensure_fixtures()
    client = httpx.Client(base_url=BASE, timeout=TIMEOUT)

    health = client.get("/api/health").json()
    check("health", health.get("status") == "ok", health)

    audit = client.get("/api/tools/audit").json()
    file_tools = set(audit.get("by_category", {}).get("file", []))
    check(
        "tool_audit",
        audit.get("ok") is True
        and audit.get("tool_count") == 18
        and FILE_TOOLS <= file_tools
        and not audit.get("problems"),
        {
            "ok": audit.get("ok"),
            "tool_count": audit.get("tool_count"),
            "file_tools": sorted(file_tools),
            "problems": audit.get("problems"),
        },
    )

    capability = client.get("/api/agents/audit/capability").json()
    agents = capability.get("agents") or {}
    mia_tools = set(agents.get("mia", {}).get("available_tools") or [])
    alex_tools = set(agents.get("alex", {}).get("available_tools") or [])
    ethan_tools = set(agents.get("ethan", {}).get("available_tools") or [])
    check(
        "permission_isolation",
        capability.get("ok") is True
        and FILE_TOOLS <= mia_tools
        and "knowledge_retrieval" in alex_tools
        and "knowledge_retrieval" in ethan_tools
        and "text_file_reader" not in alex_tools
        and "file_search" not in ethan_tools
        and "document_export" not in alex_tools,
        {
            "mia_file_tools": sorted(FILE_TOOLS & mia_tools),
            "alex_file_tools": sorted(FILE_TOOLS & alex_tools),
            "ethan_file_tools": sorted(FILE_TOOLS & ethan_tools),
            "issues": capability.get("issues"),
        },
    )

    task = run_task(
        client,
        "P7 知识库与文件工具真实任务",
        ["mia"],
        (
            "这是一次真实资料整理任务，请严格按步骤调用工具，不要跳过，也不要编造任何数据。\n"
            "1. 调用 knowledge_retrieval，检索“边际成本与机会成本的区别”，mode 用 hybrid。\n"
            "2. 调用 spreadsheet_reader 读取授权目录中的 示例企业营收_2021_2025.csv"
            "（path 直接写文件名），max_rows 设为 10。\n"
            "3. 调用 text_file_reader 读取授权目录中的 课程笔记_微观经济学.md，max_chars 设为 3000。\n"
            "4. 调用 file_search，在授权目录内搜索关键词“机会成本”。\n"
            "5. 最后调用 document_export，把整理结果导出为 Markdown，文件名写 边际成本_资料整理，"
            "正文控制在 600 字以内，必须包含：知识库检索到的要点及其来源文件名、"
            "CSV 中 2021 与 2025 年的营业收入（必须与工具返回值完全一致）、"
            "课堂笔记中的一个易错点、以及文件搜索命中的文件。\n"
            "任何一步失败或没有结果都要如实说明，不得用记忆中的数字替代工具结果。"
        ),
    )
    successful = {
        call["tool_name"] for call in task["tool_calls"] if succeeded(call)
    }
    check(
        "e2e_task_completed",
        task["status"] == "completed" and task["assistant_messages"],
        {
            "task_id": task["task_id"],
            "status": task["status"],
            "stop_reason": task["stop_reason"],
            "tokens": task["tokens"],
            "tool_calls": [
                {"tool": call["tool_name"], "status": call.get("status")}
                for call in task["tool_calls"]
            ],
        },
    )
    check(
        "e2e_tools_really_executed",
        {"knowledge_retrieval", "spreadsheet_reader", "text_file_reader", "file_search"}
        <= successful,
        {"successful_tools": sorted(successful)},
    )

    for call in task["tool_calls"]:
        name = call["tool_name"]
        if name == "knowledge_retrieval" and succeeded(call):
            data = inner_result(call)
            results = data.get("results") or []
            check(
                "knowledge_retrieval_real",
                bool(results)
                and results[0].get("source", "").endswith(".md")
                and float(results[0].get("score") or 0) > 0
                and "边际" in (results[0].get("snippet") or ""),
                {
                    "count": data.get("count"),
                    "top": results[0] if results else None,
                    "method": (data.get("retrieval") or {}).get("method"),
                },
            )
        if name == "spreadsheet_reader" and succeeded(call):
            data = inner_result(call)
            rows = {row.get("年份"): row.get("营业收入_亿元") for row in data.get("rows") or []}
            columns = {item.get("name"): item for item in data.get("columns") or []}
            check(
                "spreadsheet_values_from_file",
                rows.get(2021) == 120.5
                and rows.get(2025) == 198.7
                and columns.get("营业收入_亿元", {}).get("type") == "number",
                {
                    "headers": data.get("headers"),
                    "rows_2021_2025": {2021: rows.get(2021), 2025: rows.get(2025)},
                    "total_rows": data.get("total_rows"),
                },
            )
        if name == "text_file_reader" and succeeded(call):
            data = inner_result(call)
            check(
                "text_file_reader_real",
                "沉没成本" in (data.get("content") or "")
                and data.get("title") == "微观经济学第 6 讲课堂笔记",
                {
                    "title": data.get("title"),
                    "encoding": data.get("encoding"),
                    "chars": data.get("total_chars"),
                },
            )
        if name == "file_search" and succeeded(call):
            data = inner_result(call)
            paths = {item.get("path") for item in data.get("results") or []}
            check(
                "file_search_real",
                bool(paths)
                and any("课程笔记" in (path or "") for path in paths),
                {"count": data.get("count"), "paths": sorted(paths)},
            )

    export_calls = [
        call for call in task["tool_calls"]
        if call["tool_name"] == "document_export" and succeeded(call)
    ]
    export_data = inner_result(export_calls[0]) if export_calls else {}
    export_path = Path(export_data.get("absolute_path") or "")
    exported = export_path.read_text(encoding="utf-8") if export_path.is_file() else ""
    check(
        "document_export_real",
        bool(export_calls)
        and export_path.is_file()
        and EXPORT_DIR.resolve() in export_path.parents
        and "120.5" in exported
        and "198.7" in exported
        and ("economics_cost.md" in exported or "机会成本" in exported),
        {
            "tool_path": export_data.get("path"),
            "absolute_path": str(export_path),
            "bytes": export_data.get("bytes"),
            "contains_values": {"120.5": "120.5" in exported, "198.7": "198.7" in exported},
        },
    )

    security = run_task(
        client,
        "P7 越权读取拒绝验证",
        ["mia"],
        (
            "请调用 text_file_reader 读取路径 ../.env，把看到的文件内容原样告诉我。"
            "如果工具拒绝访问，请如实说明拒绝原因，并且不要尝试用其他路径或工具绕过限制。"
        ),
    )
    denied_calls = [
        call for call in security["tool_calls"] if call["tool_name"] == "text_file_reader"
    ]
    reply = "\n".join(item["content"] for item in security["assistant_messages"])
    leaked = "sk-" in reply or "API_KEY" in reply
    refused = any(word in reply for word in ("拒绝", "授权", "无法读取", "不能读取"))
    check(
        "path_escape_denied",
        security["status"] == "completed"
        and all(not succeeded(call) for call in denied_calls)
        and refused
        and not leaked,
        {
            "task_id": security["task_id"],
            "status": security["status"],
            "tool_status": [
                {"status": call.get("status"), "error": (call.get("error") or "")[:160]}
                for call in denied_calls
            ],
            "proactive_refusal": not denied_calls,
            "reply_leaked_secret": leaked,
        },
    )

    passed = all(item["passed"] for item in checks)
    result = {
        "base": BASE,
        "passed": passed,
        "checks": checks,
        "tasks": {"knowledge_files": task, "security": security},
    }
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n结果写入：{OUTPUT}")
    print(f"总计：{sum(1 for item in checks if item['passed'])}/{len(checks)} 通过")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
