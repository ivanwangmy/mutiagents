"""Offline round 3 probes: no Provider, judge, scoring, or production DB access.

Run init_eval_baseline_db.py with the dedicated database name first. All users
are synthetic. Existing local documents are read only; no knowledge is seeded.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "r6_eval"
DB = DATA / "round3_diagnostics_2026-12-07.sqlite3"
if not DB.is_file():
    raise SystemExit("Initialize round3_diagnostics_2026-12-07.sqlite3 first")
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{DB.as_posix()}"
os.environ["CHECKPOINTER_BACKEND"] = "sqlite"
sys.path.insert(0, str(ROOT))

from sqlalchemy import select
from app.core.knowledge_trace import capture_knowledge_calls
from app.db.session import SessionLocal, engine
from app.events.broker import event_broker, InProcessEventBackend
from app.models import Conversation, TaskExecution, User
from app.tools.base import ToolContext
from app.tools.builtin import major_knowledge_search, knowledge_retrieval, course_relation_query
from app.tools.executor import ToolExecutor
from evaluation.loader import load_all_cases
from evaluation.provenance import audit_citations


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def counts(path):
    tables = ("courses", "knowledge_sources", "knowledge_chunks", "knowledge_points", "curriculum_prerequisites")
    if not path.exists():
        return {"status": "unavailable"}
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
        return {table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in tables}


def protected_files():
    before = json.loads((DATA / "round3_protected_before_2026-12-07.json").read_text(encoding="utf-8"))
    results = []
    for name, old in before.items():
        path = Path(name) if Path(name).is_absolute() else ROOT.parent / name
        entry = {"file": name, "before_sha256": old, "after_sha256": sha(path)}
        entry["unchanged"] = entry["after_sha256"] == old
        if name == "backend/app/model/deepseek.py":
            raw = path.read_bytes()
            stripped = b"".join(line for line in raw.splitlines(keepends=True)
                                if b"from app.core.knowledge_trace import observe_model_input" not in line
                                and b"        observe_model_input(messages, call_id=call_id)" not in line)
            entry["unchanged_after_removing_readonly_observer"] = hashlib.sha256(stripped).hexdigest() == old
        results.append(entry)
    return results


async def main():
    event_broker._backend = InProcessEventBackend()
    cases = {c["case_id"]: c for c in load_all_cases()}
    baseline_path = DATA / "baseline_ark_150_run1_2026-12-07.json"
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    selected = ("PK-002", "DS-009", "TM-002")
    history = []
    for cid in selected:
        row = next(r for r in baseline["results"] if r["case_id"] == cid)
        history.append({"case_id": cid, "status": row.get("status"), "stop_reason": row.get("stop_reason"),
                        "tools": [{k: t.get(k) for k in ("name", "ok", "error_type", "duration_ms", "call_id")}
                                  for t in row.get("tool_trace", [])],
                        "evidence_payload_retained": bool(row.get("knowledge_trace")),
                        "cause": "未确认：历史结果没有保存检索证据正文与来源 ID"})
    rows = []
    async with SessionLocal() as db:
        user = (await db.execute(select(User).where(User.email == "eval-student@example.invalid"))).scalars().one()
        user_id = user.id
    for cid in selected:
        async with SessionLocal() as db:
            conv = Conversation(title="SYNTHETIC round3 offline " + cid, created_by=user_id, selected_agent_ids=["mia"])
            db.add(conv)
            await db.flush()
            task = TaskExecution(conversation_id=conv.id, context_user_id=user_id, participating_agent_ids=["mia"],
                                 status="running")
            db.add(task)
            await db.commit()
            conv_id, task_id = conv.id, task.id
        tools = [major_knowledge_search.build_tool(), knowledge_retrieval.build_tool(), course_relation_query.build_tool()]
        context = ToolContext(agent_id="mia", task_id=task_id, conversation_id=conv_id,
                              max_calls={tool.name: 1 for tool in tools})
        with capture_knowledge_calls() as capture:
            for index, tool in enumerate(tools):
                arguments = ({"question": cases[cid]["user_input"]} if tool.name == "knowledge_retrieval" else
                             {"query": cases[cid]["user_input"]} if tool.name == "major_knowledge_search" else {})
                await ToolExecutor().execute(name=tool.name, tool=tool, arguments=arguments, context=context,
                    task_id=task_id, conversation_id=conv_id, call_id=f"r3-{cid}-{index}")
            await event_broker.emit("knowledge_retrieval_diagnostics", task_id=task_id,
                conversation_id=conv_id, agent_id="mia", payload={"calls": capture.calls})
            rows.append({"case_id": cid, "task_id": task_id, "knowledge_trace": capture.calls,
                         "citation_audit": audit_citations([], capture.calls), "answer_generated": False,
                         "quality_score": None})
        async with SessionLocal() as db:
            task = await db.get(TaskExecution, task_id)
            task.status = "completed"
            task.stop_reason = "offline_tool_probe_only"
            task.finished_at = datetime.now(timezone.utc)
            await db.commit()
    report = {"generated_at": datetime.now(timezone.utc).isoformat(), "kind": "offline_real_tools_synthetic_identity",
        "real_model_calls": 0, "judge_calls": 0, "quality_improvement": "未确认，待知识库接入验证",
        "database": DB.name, "baseline_sha256": sha(baseline_path),
        "baseline_prompt_version": baseline.get("runtime", {}).get("judge_prompt_version"),
        "database_counts_at_inspection": {name: counts(DATA / name) for name in
            ("baseline_frozen.sqlite3", "round2_diagnostics_2026-12-07.sqlite3", DB.name)},
        "coverage_limit": "当前隔离库观测，不代表原始运行时状态或生产知识库覆盖率；本地命中不证明相关性或本校事实",
        "historical": history, "current_probes": rows, "protected_files": protected_files()}
    output = DATA / ("round3_offline_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + ".json")
    with output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
    print(json.dumps({"report": output.name, "real_model_calls": 0,
        "probes": [{"case_id": row["case_id"], "tools": [{"tool": trace["tool"], "status": trace["status"],
            "hits": trace["hit_count"]} for trace in row["knowledge_trace"]]} for row in rows]}, ensure_ascii=False))
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
