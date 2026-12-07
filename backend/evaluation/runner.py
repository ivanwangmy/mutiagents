"""第六轮真实 Harness：用真实任务链路执行测试用例。

执行路径与线上一致：``create_task_and_message → run_task``（LangGraph + 真实工具
权限 + 真实 Checkpointer），不使用 Prompt 单测代替。

模式：

- ``mock``：脚本化模型输出，只验证调度、计划、工具与落库链路，分数不代表教学质量；
- ``real``：真实 DeepSeek，记录真实 token、耗时与工具调用；
- 缺密钥 / 课堂场景无真实 PPT / 设计场景未接入时标记 ``blocked``，不生成假分数。

运行（在 backend 目录）：
``python -m evaluation.runner --mode mock --limit 3``
``python -m evaluation.runner --mode real --category 课程知识教学``
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.core.config import settings
from app.db.session import SessionLocal
from app.memory.runtime import memory_runtime
from app.model.base import ModelResponse, ModelStreamChunk, ModelUsage
from app.model.diagnostics import capture_model_calls
from app.models import (
    Conversation,
    Course,
    Message,
    TaskEvent,
    TaskExecution,
    TeachingExperience,
    User,
)
from app.services import evaluation_service
from app.services.task_service import create_task_and_message, run_task
from evaluation.judge import JUDGE_PROMPT_VERSION, evaluate_with_judge
from evaluation.loader import compute_test_set_version, load_all_cases
from evaluation.rules import RuleInput, run_rules
from evaluation.store import save_case_result
from evaluation.provenance import inspect_citations

PREFIX = "R6EVAL-"
DEFAULT_OUTPUT = Path("data/r6_eval/summary.json")


@dataclass(slots=True)
class RunOptions:
    mode: str = "mock"
    category: str | None = None
    case_ids: list[str] = field(default_factory=list)
    limit: int | None = None
    judge: bool = True
    keep_data: bool = False
    output: Path = DEFAULT_OUTPUT


@dataclass(slots=True)
class HarnessContext:
    school_id: str
    student_id: str
    teacher_id: str | None
    course_id: str | None
    course_name: str | None


class _ScriptedProvider:
    """mock 模式：脚本化决策输出，明确标注不代表真实教学质量。"""

    name = "mock-scripted"
    supports_native_tools = False

    def __init__(self, content: str) -> None:
        self.content = content

    async def complete(self, messages, **kwargs) -> ModelResponse:
        decision = {
            "action": "RESPOND",
            "receiver": None,
            "content": self.content,
            "reason": "mock 模式脚本化输出",
            "tool": None,
            "reply_to": None,
            "next_speaker": None,
        }
        return ModelResponse(
            content=json.dumps(decision, ensure_ascii=False),
            finish_reason="stop",
            usage=ModelUsage(),
            model="mock-scripted",
        )

    async def stream(self, messages, **kwargs):
        """单 Agent 路径使用流式接口；保持 mock 不触碰真实 Provider。"""
        yield ModelStreamChunk(type="text", text=self.content)
        yield ModelStreamChunk(
            type="done", finish_reason="stop", usage=ModelUsage(), meta={"model": self.name}
        )


class _ScriptedRegistry:
    def __init__(self, provider: _ScriptedProvider) -> None:
        self.provider = provider

    def get(self, **kwargs) -> _ScriptedProvider:
        return self.provider


def mock_answer(case: dict[str, Any]) -> str:
    points = "、".join(case.get("expected_knowledge_points") or []) or "该知识点"
    answers = "、".join(case.get("expected_answer_points") or []) or "关键结论"
    return (
        "（mock 模式脚本化输出，仅用于验证 Harness 链路，不代表真实教学质量。）"
        f"本次围绕{points}展开，覆盖要点包括：{answers}。"
        "这里刻意不生成新的学科事实，避免把脚本内容误当作教学结论。"
    )


def blocked_reason(case: dict[str, Any], context: HarnessContext) -> str | None:
    scene = str((case.get("context") or {}).get("scene") or "discussion")
    if scene == "classroom":
        return "classroom_scene_requires_real_presentation"
    if scene == "design":
        return "design_scene_not_wired_to_harness"
    if context.student_id is None:
        return "missing_student_account"
    return None


def collect_messages(rows: list[Message]) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = []
    for row in rows:
        if not row.sender_agent_id:
            continue
        messages.append(
            {
                "agent_id": row.sender_agent_id,
                "message_type": row.message_type,
                "content": row.content,
                "meta": row.meta or {},
            }
        )
    return messages


def collect_tool_trace(events: list[TaskEvent]) -> list[dict[str, Any]]:
    trace: list[dict[str, Any]] = []
    for event in events:
        if event.event_type not in {"tool_completed", "tool_failed"}:
            continue
        payload = event.payload or {}
        trace.append(
            {
                "name": payload.get("tool"),
                "ok": bool(payload.get("ok")),
                "error": payload.get("error"),
                "duration_ms": payload.get("duration_ms"),
                "call_id": payload.get("call_id"),
                "agent_id": event.agent_id,
            }
        )
    return trace


def collect_model_diagnostics(events: list[TaskEvent]) -> list[dict[str, Any]]:
    diagnostics: list[dict[str, Any]] = []
    for event in events:
        payload = event.payload or {}
        entry = payload.get("model_diagnostics")
        if event.event_type == "model_call_diagnostics":
            diagnostics.extend(payload.get("attempts") or [])
        if event.event_type == "task_failed" and isinstance(entry, dict):
            diagnostics.append(entry)
    return diagnostics


def collect_knowledge_trace(events: list[TaskEvent]) -> list[dict[str, Any]]:
    traces: dict[tuple[str | None, str | None], dict[str, Any]] = {}
    for event in events:
        payload = event.payload or {}
        entries = ([payload["trace"]] if event.event_type == "knowledge_retrieval" and payload.get("trace")
                   else payload.get("calls", []) if event.event_type == "knowledge_retrieval_diagnostics" else [])
        for entry in entries:
            traces[(entry.get("task_id"), entry.get("tool_call_id"))] = entry
    return list(traces.values())


def unscored_task_failure() -> tuple[dict[str, Any], dict[str, Any]]:
    """Keep operational failures out of answer-quality metrics."""
    return (
        {"status": "not_scored", "reason": "task_failed", "failure_labels": []},
        {"status": "skipped", "reason": "task_failed", "weighted_score": None},
    )


def final_failed_model_calls(diagnostics: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A recovered attempt is not a failure; swallowed terminal errors still are."""
    calls: dict[str, dict[str, Any]] = {}
    for entry in diagnostics:
        if not entry.get("call_id") or not entry.get("attempt") or entry.get("purpose") == "judge":
            continue
        previous = calls.get(entry["call_id"])
        if previous is None or entry["attempt"] >= previous["attempt"]:
            calls[entry["call_id"]] = entry
    return [entry for entry in calls.values() if entry.get("outcome") in {"failed", "cancelled"}]


def join_output(messages: list[dict[str, Any]]) -> str:
    parts = []
    for message in messages:
        content = str(message.get("content") or "").strip()
        if content:
            parts.append(f"【{message['agent_id']}】{content}")
    return "\n\n".join(parts)


async def _load_context(case: dict[str, Any]) -> HarnessContext | None:
    course_name = str((case.get("course_profile") or {}).get("course") or "")
    async with SessionLocal() as db:
        student = (
            await db.execute(
                select(User)
                .where(User.role == "student", User.status == "active")
                .order_by(User.created_at)
            )
        ).scalars().first()
        if student is None:
            return None
        teacher = (
            await db.execute(
                select(User)
                .where(User.role == "teacher", User.status == "active")
                .order_by(User.created_at)
            )
        ).scalars().first()
        course = (
            await db.execute(
                select(Course).where(
                    Course.school_id == student.school_id,
                    Course.name == course_name,
                    Course.deleted_at.is_(None),
                )
            )
        ).scalars().first()
        fallback_course = None
        if course is None:
            fallback_course = (
                await db.execute(
                    select(Course)
                    .where(
                        Course.school_id == student.school_id,
                        Course.deleted_at.is_(None),
                    )
                    .order_by(Course.created_at)
                )
            ).scalars().first()
        return HarnessContext(
            school_id=student.school_id,
            student_id=student.id,
            teacher_id=teacher.id if teacher else None,
            course_id=course.id if course else None,
            course_name=course.name if course else None,
        )


async def _create_conversation(case: dict[str, Any], context: HarnessContext) -> Conversation:
    case_course = str((case.get("course_profile") or {}).get("course") or "")
    course_id = context.course_id if case_course == context.course_name else None
    participants = list((case.get("context") or {}).get("participants") or [])
    async with SessionLocal() as db:
        conversation = Conversation(
            title=f"{PREFIX}{case['case_id']}-{int(time.time() * 1000)}",
            course_id=course_id,
            created_by=context.student_id,
            selected_agent_ids=participants,
            purpose="chat",
            topic=str(case.get("course_profile", {}).get("knowledge_point") or "")[:80],
        )
        db.add(conversation)
        await db.flush()
        # 连续学习用例只重放学生的历史提问，不伪造历史 Agent 回答。
        for prior in (case.get("context") or {}).get("prior_messages") or []:
            db.add(
                Message(
                    conversation_id=conversation.id,
                    sender_type="user",
                    sender_agent_id=None,
                    message_type="question",
                    content=str(prior),
                )
            )
        await db.commit()
        await db.refresh(conversation)
        return conversation


async def _apply_setup(case: dict[str, Any], context: HarnessContext) -> list[str]:
    """按用例声明写入经验库夹具，仅用于验证 active/candidate/deprecated 过滤。

    夹具带 source_case_id 与固定标题，运行结束立即清理，不会进入真实教学经验池。
    """
    setup = (case.get("context") or {}).get("setup") or {}
    experience = setup.get("experience")
    if not isinstance(experience, dict):
        return []
    status = str(experience.get("status") or "candidate")
    async with SessionLocal() as db:
        row = TeachingExperience(
            school_id=context.school_id,
            course_id=context.course_id,
            knowledge_point_id=None,
            agent_id="mia",
            title=str(experience.get("title") or f"{PREFIX}经验夹具")[:200],
            content="第六轮评测夹具：仅验证检索过滤，不代表真实教学经验。",
            problem_pattern=str(experience.get("problem_pattern") or ""),
            recommended_strategies=list(experience.get("recommended_strategies") or []),
            scope="course" if context.course_id else "global",
            status=status,
            source_case_id=str(case.get("case_id") or ""),
            validation_count=2 if status == "active" else 0,
        )
        db.add(row)
        await db.commit()
        await db.refresh(row)
        return [row.id]


async def _cleanup_setup(ids: list[str]) -> None:
    if not ids:
        return
    async with SessionLocal() as db:
        for row_id in ids:
            row = await db.get(TeachingExperience, row_id)
            if row is not None:
                await db.delete(row)
        await db.commit()


async def run_case(
    case: dict[str, Any],
    options: RunOptions,
    *,
    version_set: dict[str, Any] | None = None,
    version_snapshot_id: str | None = None,
    created_by: str | None = None,
) -> dict[str, Any]:
    started = time.perf_counter()
    case_id = str(case["case_id"])
    context = await _load_context(case)
    if context is None:
        return {
            "case_id": case_id,
            "category": case.get("category"),
            "status": "blocked",
            "reason": "missing_student_account",
            "elapsed_seconds": 0,
        }
    reason = blocked_reason(case, context)
    if reason:
        record = await _save_blocked(case, options, context, reason, version_set, version_snapshot_id, created_by)
        return {
            "case_id": case_id,
            "category": case.get("category"),
            "status": "blocked",
            "reason": reason,
            "evaluation_id": record.id,
            "elapsed_seconds": 0,
        }

    fixture_ids = await _apply_setup(case, context)
    conversation = await _create_conversation(case, context)
    task, _user_message = await create_task_and_message(
        conversation, str(case["user_input"]), context_user_id=context.student_id
    )

    import importlib

    discussion_module = importlib.import_module("app.agents.discussion")
    executor_module = importlib.import_module("app.agents.executor")
    graph_module = importlib.import_module("app.agents.graph")

    original_discussion_registry = discussion_module.model_registry
    original_executor_registry = executor_module.model_registry
    original_graph_registry = graph_module.model_registry
    if options.mode == "mock":
        scripted_registry = _ScriptedRegistry(_ScriptedProvider(mock_answer(case)))
        discussion_module.model_registry = scripted_registry
        executor_module.model_registry = scripted_registry
        graph_module.model_registry = scripted_registry
    try:
        await run_task(task.id)
    finally:
        discussion_module.model_registry = original_discussion_registry
        executor_module.model_registry = original_executor_registry
        graph_module.model_registry = original_graph_registry

    async with SessionLocal() as db:
        task_row = await db.get(TaskExecution, task.id)
        message_rows = list(
            (
                await db.execute(
                    select(Message)
                    .where(Message.conversation_id == conversation.id)
                    .order_by(Message.created_at.asc(), Message.id.asc())
                )
            ).scalars().all()
        )
        event_rows = list(
            (
                await db.execute(
                    select(TaskEvent)
                    .where(TaskEvent.task_id == task.id)
                    .order_by(TaskEvent.id.asc())
                )
            ).scalars().all()
        )

    messages = collect_messages(message_rows)
    tool_trace = collect_tool_trace(event_rows)
    model_diagnostics = collect_model_diagnostics(event_rows)
    knowledge_trace = collect_knowledge_trace(event_rows)
    actual_output = join_output(messages)
    actual_plan = (task_row.teaching_plan if task_row else None) or {}
    latency_ms = None
    if task_row and task_row.finished_at and task_row.started_at:
        latency_ms = int((task_row.finished_at - task_row.started_at).total_seconds() * 1000)
    if latency_ms is None:
        latency_ms = int((time.perf_counter() - started) * 1000)

    unresolved_calls = final_failed_model_calls(model_diagnostics)
    status = "completed" if getattr(task_row, "status", "") == "completed" and not unresolved_calls else "failed"
    if status == "completed":
        rule_report = run_rules(
            RuleInput(
                case=case,
                actual_output=actual_output,
                actual_plan=actual_plan,
                messages=messages,
                tool_trace=tool_trace,
                available_pages=None,
            )
        )
    else:
        # A model/service failure is operational evidence, not a quality score.
        rule_report, judge_result = unscored_task_failure()

    if status == "completed" and options.mode == "mock":
        judge_result: dict[str, Any] = {
            "status": "skipped",
            "reason": "mock_mode",
            "weighted_score": None,
        }
    elif status == "completed" and options.judge:
        with capture_model_calls() as judge_attempts:
            judge_result = await evaluate_with_judge(
                case,
                actual_output=actual_output,
                actual_plan=actual_plan,
                tool_trace=tool_trace,
            )
        model_diagnostics.extend({**entry, "purpose": "judge"} for entry in judge_attempts)
    elif status == "completed":
        judge_result = {"status": "skipped", "reason": "judge_disabled"}

    async with SessionLocal() as db:
        citation_audit = await inspect_citations(db, user=await db.get(User, conversation.created_by),
            messages=messages, traces=knowledge_trace)
        record = await save_case_result(
            db,
            school_id=context.school_id,
            case=case,
            mode=options.mode,
            status=status,
            actual_plan=actual_plan,
            actual_output=actual_output,
            messages=messages,
            tool_trace=tool_trace,
            rule_report=rule_report,
            judge_result=judge_result,
            model_diagnostics=model_diagnostics,
            knowledge_trace=knowledge_trace,
            citation_audit=citation_audit,
            task=task_row,
            latency_ms=latency_ms,
            version_set=version_set,
            version_snapshot_id=version_snapshot_id,
            model_name=settings.model_name if options.mode == "real" else "mock-scripted",
            prompt_tokens=int(getattr(task_row, "prompt_tokens", 0) or 0),
            completion_tokens=int(getattr(task_row, "completion_tokens", 0) or 0),
            created_by=created_by,
        )

    if not options.keep_data:
        await _cleanup_conversation(conversation.id)
        await _cleanup_setup(fixture_ids)

    return {
        "case_id": case_id,
        "category": case.get("category"),
        "status": status,
        "task_status": getattr(task_row, "status", None),
        "stop_reason": getattr(task_row, "stop_reason", None),
        "task_error": getattr(task_row, "error", None),
        "operational_failure_reason": (
            unresolved_calls[-1].get("error_kind", "model_call_failed") if unresolved_calls
            else getattr(task_row, "stop_reason", None) if status == "failed" else None
        ),
        "model_diagnostics": model_diagnostics,
        "knowledge_trace": knowledge_trace,
        "citation_audit": citation_audit,
        "evaluation_id": record.id,
        "rule_total_score": rule_report.get("total_score"),
        "rule_failed": (rule_report.get("summary") or {}).get("failed"),
        "rule_skipped": (rule_report.get("summary") or {}).get("skipped"),
        "failure_labels": rule_report.get("failure_labels"),
        "judge_status": judge_result.get("status"),
        "judge_score": judge_result.get("weighted_score"),
        "judge_result": judge_result,
        "rule_report": rule_report,
        "actual_output": actual_output,
        "actual_plan": actual_plan,
        "messages": messages,
        "tool_trace": tool_trace,
        "agents": sorted({item["agent_id"] for item in messages}),
        "tool_calls": len(tool_trace),
        "model_calls": int(getattr(task_row, "model_calls", 0) or 0),
        "prompt_tokens": int(getattr(task_row, "prompt_tokens", 0) or 0),
        "completion_tokens": int(getattr(task_row, "completion_tokens", 0) or 0),
        "latency_ms": latency_ms,
        "elapsed_seconds": round(time.perf_counter() - started, 2),
        "model_name": settings.model_name if options.mode == "real" else "mock-scripted",
        "model_provider": settings.model_provider if options.mode == "real" else "mock",
    }


async def _save_blocked(
    case: dict[str, Any],
    options: RunOptions,
    context: HarnessContext,
    reason: str,
    version_set: dict[str, Any] | None,
    version_snapshot_id: str | None,
    created_by: str | None,
) -> Any:
    async with SessionLocal() as db:
        return await save_case_result(
            db,
            school_id=context.school_id,
            case=case,
            mode=options.mode,
            status="blocked",
            actual_plan=None,
            actual_output="",
            messages=[],
            tool_trace=[],
            rule_report={"failure_labels": ["blocked"], "review_required": True},
            judge_result={"status": "blocked", "reason": reason},
            version_set=version_set,
            version_snapshot_id=version_snapshot_id,
            notes=reason,
            created_by=created_by,
        )


async def _cleanup_conversation(conversation_id: str) -> None:
    async with SessionLocal() as db:
        row = await db.get(Conversation, conversation_id)
        if row is not None:
            await db.delete(row)
            await db.commit()


async def run_dataset(options: RunOptions) -> dict[str, Any]:
    if options.mode == "real":
        if not settings.model_configured:
            raise SystemExit("缺少模型 API Key；请在 backend/.env 配置 ARK_API_KEY")
        if settings.model_provider == "ark" and not settings.ark_model.strip():
            raise SystemExit("已检测到 ARK_API_KEY，但缺少 ARK_MODEL；请填写火山方舟推理接入点 ID")

    cases = load_all_cases()
    if options.category:
        cases = [case for case in cases if case["category"] == options.category]
    if options.case_ids:
        wanted = set(options.case_ids)
        cases = [case for case in cases if case["case_id"] in wanted]
    if options.limit is not None:
        cases = cases[: max(0, options.limit)]
    if not cases:
        raise SystemExit("没有匹配的用例")

    version = compute_test_set_version(load_all_cases())
    snapshot = None
    async with SessionLocal() as db:
        first = cases[0]
        context = await _load_context(first)
        if context is None:
            raise SystemExit("真实库缺少学生账号，无法执行 Harness")
        snapshot = await evaluation_service.create_version_snapshot(
            db,
            school_id=context.school_id,
            label=f"{PREFIX}{options.mode}-{int(time.time())}",
            test_set_version=version,
            created_by=context.student_id,
            note="第六轮 Harness 自动快照",
        )
    version_set = (snapshot.payload or {}).get("component_hashes", {})

    results = []
    for case in cases:
        result = await run_case(
            case,
            options,
            version_set=version_set,
            version_snapshot_id=snapshot.id,
            created_by=context.student_id,
        )
        results.append(result)
        print(
            f"[{result['case_id']}] {result['status']}"
            f" rule={result.get('rule_total_score')}"
            f" judge={result.get('judge_status')}:{result.get('judge_score')}"
        )

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": options.mode,
        "runtime": {
            "provider": settings.model_provider if options.mode == "real" else "mock",
            "model": settings.model_name if options.mode == "real" else "mock-scripted",
            "base_url": settings.model_base_url if options.mode == "real" else None,
            "thinking_enabled": (
                settings.deepseek_thinking_enabled if options.mode == "real" else False
            ),
            "memory_extraction_enabled": (
                settings.memory_extraction_enabled if options.mode == "real" else False
            ),
            "experience_extraction_enabled": (
                settings.experience_extraction_enabled if options.mode == "real" else False
            ),
            "student_memory_enabled": (
                settings.student_memory_enabled if options.mode == "real" else False
            ),
            "judge_prompt_version": JUDGE_PROMPT_VERSION,
            "judge_temperature": 0.0,
        },
        "test_set_version": version,
        "version_snapshot_id": snapshot.id,
        "version_set": version_set,
        "case_count": len(results),
        "results": results,
        "blocked": [item for item in results if item["status"] == "blocked"],
    }
    options.output.parent.mkdir(parents=True, exist_ok=True)
    options.output.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return summary


def _parse_args(argv: list[str]) -> RunOptions:
    parser = argparse.ArgumentParser(description="第六轮 Agent 测试 Harness")
    parser.add_argument("--mode", choices=["mock", "real"], default="mock")
    parser.add_argument("--category", default=None)
    parser.add_argument("--case-id", action="append", default=[])
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--no-judge", action="store_true")
    parser.add_argument("--keep-data", action="store_true")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    args = parser.parse_args(argv)
    return RunOptions(
        mode=args.mode,
        category=args.category,
        case_ids=list(args.case_id),
        limit=args.limit,
        judge=not args.no_judge,
        keep_data=args.keep_data,
        output=Path(args.output),
    )


async def _main(argv: list[str]) -> int:
    from app.agents.registry import registry

    registry.load()
    await memory_runtime.start()
    try:
        options = _parse_args(argv)
        summary = await run_dataset(options)
        print(
            f"完成：{summary['case_count']} 条，blocked {len(summary['blocked'])} 条，"
            f"结果写入 {options.output}"
        )
    finally:
        await memory_runtime.stop()
    return 0


def main(argv: list[str] | None = None) -> int:
    # psycopg 异步模式不支持 ProactorEventLoop，必须在 asyncio.run 之前设置。
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    return asyncio.run(_main(list(argv) if argv is not None else sys.argv[1:]))


if __name__ == "__main__":
    raise SystemExit(main())
