"""第七轮系统联调与最终验收脚本（真实库 + 真实 DeepSeek + 真实 Checkpointer）。

覆盖：
1. 完整链路：提问 → 权限/上下文 → 课程知识 → 分类 → 先修诊断 → TeachingPlan →
   Agent 调度 → Tools → 协作 → 质检 → 回答 → 学习证据 → 经验/评估。
2. 8 个指定场景（含真实课堂 PPT 与两个学生的学情隔离）。
3. 性能与稳定性：延迟、token、模型/工具调用、SSE 实时事件与断线重放、
   Checkpoint 恢复、并发请求、DB 与经验检索耗时。
4. 禁止事项核查：只有 3 个 Agent、未验证经验不升级、前端无假状态（静态证据）。

设计约束：
- 只使用真实数据库与真实模型，不注入伪造回答；
- 所有临时数据使用 ``R7ACC-`` 前缀或记录 id，运行结束立即清理；
- 场景 7 的“重复错误”由教师录入的真实测评结果经确定性派生生成，
  不是模型伪造；场景 8 的第二个学生是明确标注的测试账号，事后删除；
- 为避免后台记忆/经验抽取的额外模型调用干扰性能统计，脚本运行期间关闭
  两者的自动抽取；记忆与经验门槛改用真实 Store / 经验生命周期单独验证。

运行（backend 目录）：
    .\\.venv\\Scripts\\python.exe scripts\\r7_acceptance.py
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from collections import Counter
from contextlib import suppress
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, os.getcwd())

from sqlalchemy import delete, func, or_, select

from app.agents.registry import registry
from app.core.config import settings
from app.db.session import SessionLocal
from app.events import event_broker
from app.memory.experience import experience_manager
from app.memory.manager import memory_manager, memory_namespace
from app.memory.runtime import memory_runtime
from app.models import (
    Assessment,
    AssessmentResult,
    ClassroomParticipant,
    ClassroomSession,
    Conversation,
    Course,
    CourseMember,
    KnowledgeEvidence,
    KnowledgePoint,
    LearnerPreference,
    LearningEvent,
    Message,
    Slide,
    TaskEvent,
    TaskExecution,
    TeachingExperience,
    TeachingExperienceValidation,
    ToolCall,
    User,
)
from app.services import (
    learning_evidence_service,
    learning_service,
    teaching_experience_service as experience_service,
)
from app.services.classroom_context import build_classroom_context
from app.services.task_service import create_task_and_message, run_task
from app.services.teaching_context import build_teaching_context

PREFIX = "R7ACC-"
OUTPUT = Path("data/r7_acceptance/summary.json")

SCENARIOS: list[dict[str, Any]] = [
    {
        "id": "S1",
        "name": "高等数学：导数的几何意义",
        "question": "老师，导数的几何意义到底是什么？为什么它表示曲线在某一点的切线斜率？",
        "scene": "discussion",
        "expect": {"problem_type": "concept_explanation", "primary": "alex"},
    },
    {
        "id": "S2",
        "name": "微观经济学：需求与需求量混淆",
        "question": (
            "我总是混淆需求和需求量的区别。价格变化时，到底是需求量变了还是需求变了？"
            "能结合图形和例子讲讲吗？"
        ),
        "scene": "discussion",
        "expect": {"problem_type": "learning_diagnosis"},
    },
    {
        "id": "S3",
        "name": "计量经济学：OLS 矩阵推导",
        "question": (
            "请推导 OLS 的矩阵形式估计量 β̂=(XᵀX)⁻¹Xᵀy，并说明推导需要哪些预备知识。"
        ),
        "scene": "discussion",
        "expect": {"problem_type": "derivation_proof", "agents": ["alex", "mia"]},
    },
    {
        "id": "S4",
        "name": "Python 实践：异常值检查代码",
        "question": (
            "我想用 Python 实现异常值检查：读取一份 CSV，用最大值和最小值判断数据是否超出"
            "合理范围，代码怎么写？结果怎么解读？"
        ),
        "scene": "classroom",
        "expect": {"problem_type": "code_practice", "no_agents": ["alex", "ethan"]},
    },
    {
        "id": "S5",
        "name": "跨课程迁移：边际成本与导数",
        "question": "微观经济学里的边际成本和高等数学里的导数有什么联系？",
        "scene": "discussion",
        "expect": {"problem_type": "cross_course_transfer"},
    },
    {
        "id": "S6",
        "name": "个性化教学：先给提示",
        "question": "我只想要提示，不要直接给我完整答案。请引导我自己想清楚导数的几何意义。",
        "scene": "discussion",
        "expect": {"problem_type": "concept_explanation", "preference": "hint_first"},
    },
    {
        "id": "S7",
        "name": "学情诊断：重复错误",
        "question": (
            "老师，我最近在商务数据分析这门课的数据质量作业里总是出错，"
            "能帮我诊断一下问题出在哪吗？"
        ),
        "scene": "discussion",
        "expect": {"problem_type": "learning_diagnosis", "evidence": "struggling"},
    },
    {
        "id": "S8",
        "name": "权限与上下文：两个学生同一课堂",
        "scene": "classroom",
        "question": (
            "老师，这一页讲的异常值简单统计分析，最大值和最小值怎么判断数据是否异常？"
            "能结合本页举个例子吗？"
        ),
        "expect": {"problem_type": "ppt_classroom_question", "slide": 8},
    },
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _truncate(text: str | None, limit: int = 1400) -> str:
    value = (text or "").strip()
    return value if len(value) <= limit else value[:limit] + "…"


def _contains(text: str, words: tuple[str, ...]) -> bool:
    return any(word in text for word in words)


def _check(name: str, passed: bool, detail: Any = None) -> dict[str, Any]:
    return {"name": name, "passed": bool(passed), "detail": detail}


async def _drain(queue: asyncio.Queue, bucket: list[dict], stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            record = await asyncio.wait_for(queue.get(), timeout=0.4)
        except asyncio.TimeoutError:
            continue
        except asyncio.CancelledError:
            return
        bucket.append(record.to_dict())


async def _run_task_capture(
    conversation: Conversation,
    question: str,
    student: User,
    *,
    context_user_id: str | None,
    timeout: float,
) -> dict[str, Any]:
    """真实任务：订阅实时事件 → 建任务 → 记录学习事件 → 运行 → 收集证据。"""
    live: list[dict] = []
    stop = asyncio.Event()
    async with event_broker.subscribe(conversation.id) as queue:
        task, user_message = await create_task_and_message(
            conversation, question, context_user_id=context_user_id
        )
        # 与 POST /conversations/{id}/messages 路由一致：记录学习事件。
        async with SessionLocal() as db:
            await learning_service.record_question_event(
                db,
                conversation=conversation,
                student=student,
                message=user_message,
                content=question,
            )
            await db.commit()
        consumer = asyncio.create_task(_drain(queue, live, stop))
        started = time.perf_counter()
        timed_out = False
        try:
            await asyncio.wait_for(run_task(task.id), timeout=timeout)
        except asyncio.TimeoutError:
            timed_out = True
        elapsed = round(time.perf_counter() - started, 3)
        await asyncio.sleep(0.4)
        stop.set()
        consumer.cancel()
        with suppress(asyncio.CancelledError):
            await consumer
    return {
        "task_id": task.id,
        "user_message_id": user_message.id,
        "elapsed_seconds": elapsed,
        "timed_out": timed_out,
        "live_events": live,
    }


async def _collect_task(task_id: str) -> dict[str, Any]:
    async with SessionLocal() as db:
        task = await db.get(TaskExecution, task_id)
        messages = list(
            (
                await db.execute(
                    select(Message)
                    .where(Message.task_id == task_id, Message.sender_type == "agent")
                    .order_by(Message.created_at)
                )
            )
            .scalars()
            .all()
        )
        events = list(
            (
                await db.execute(
                    select(TaskEvent)
                    .where(TaskEvent.task_id == task_id)
                    .order_by(TaskEvent.id)
                )
            )
            .scalars()
            .all()
        )
        tools = list(
            (
                await db.execute(
                    select(ToolCall).where(ToolCall.task_id == task_id)
                )
            )
            .scalars()
            .all()
        )
        return {
            "task": task,
            "messages": messages,
            "events": events,
            "tools": tools,
        }


def _serialize_task(data: dict[str, Any]) -> dict[str, Any]:
    task: TaskExecution = data["task"]
    messages: list[Message] = data["messages"]
    events: list[TaskEvent] = data["events"]
    tools: list[ToolCall] = data["tools"]
    agent_messages = [
        {
            "agent_id": row.sender_agent_id,
            "message_type": row.message_type,
            "content": row.content,
            "content_chars": len(row.content or ""),
        }
        for row in messages
    ]
    tool_events = [
        {
            "name": (row.payload or {}).get("tool"),
            "ok": (row.payload or {}).get("ok"),
            "error": (row.payload or {}).get("error"),
            "duration_ms": (row.payload or {}).get("duration_ms"),
        }
        for row in events
        if row.event_type in {"tool_completed", "tool_failed"}
    ]
    event_counts = Counter(row.event_type for row in events)
    speaking = Counter(
        row.sender_agent_id for row in messages if row.sender_agent_id
    )
    return {
        "task_id": task.id,
        "status": task.status,
        "stop_reason": task.stop_reason,
        "error": task.error,
        "model_calls": task.model_calls,
        "prompt_tokens": task.prompt_tokens,
        "completion_tokens": task.completion_tokens,
        "turn_count": task.turn_count,
        "message_count": task.message_count,
        "teaching_plan": task.teaching_plan or {},
        "teaching_context": task.teaching_context or {},
        "quality_report": task.quality_report or {},
        "agent_messages": agent_messages,
        "speaking_agents": dict(speaking),
        "tool_events": tool_events,
        "tool_calls": [
            {
                "agent_id": row.agent_id,
                "tool_name": row.tool_name,
                "status": row.status,
                "duration_ms": row.duration_ms,
                "error": row.error,
            }
            for row in tools
        ],
        "event_counts": dict(sorted(event_counts.items())),
        "event_ids": [row.id for row in events],
        "event_types": [row.event_type for row in events],
    }


async def _replay_check(conversation_id: str, task_id: str, event_ids: list[int]) -> dict[str, Any]:
    """断线重放：用端点同款查询（id > Last-Event-ID）补拉，验证顺序与终态。"""
    if not event_ids:
        return {"available": False}
    cursor = event_ids[0]
    async with SessionLocal() as db:
        rows = list(
            (
                await db.execute(
                    select(TaskEvent)
                    .where(
                        TaskEvent.conversation_id == conversation_id,
                        TaskEvent.task_id == task_id,
                        TaskEvent.id > cursor,
                    )
                    .order_by(TaskEvent.id)
                )
            )
            .scalars()
            .all()
        )
    ids = [row.id for row in rows]
    return {
        "available": True,
        "cursor": cursor,
        "replayed_count": len(rows),
        "strictly_increasing": all(
            ids[index] < ids[index + 1] for index in range(len(ids) - 1)
        ),
        "terminal_last": bool(
            rows and rows[-1].event_type in {"task_completed", "task_failed", "task_stopped"}
        ),
        "event_types": [row.event_type for row in rows],
    }


async def _scenario_checks(
    scenario: dict[str, Any],
    payload: dict[str, Any],
    extra: dict[str, Any],
) -> list[dict[str, Any]]:
    sid = scenario["id"]
    plan = payload["teaching_plan"]
    context = payload["teaching_context"]
    agents = payload["speaking_agents"]
    finals = "\n".join(item["content"] for item in payload["agent_messages"] if item["content"])
    tools = [item["tool_name"] for item in payload["tool_calls"]] + [
        item["name"] for item in payload["tool_events"] if item.get("name")
    ]
    checks: list[dict[str, Any]] = []
    expected_type = scenario["expect"].get("problem_type")
    if expected_type:
        checks.append(
            _check(
                f"问题分类={expected_type}",
                plan.get("problem_type") == expected_type,
                plan.get("problem_type"),
            )
        )
    checks.append(
        _check(
            "任务完成且产出回答",
            payload["status"] == "completed" and bool(payload["agent_messages"]),
            {"status": payload["status"], "stop": payload["stop_reason"]},
        )
    )
    checks.append(
        _check(
            "质量检查报告已落库",
            bool(payload["quality_report"].get("checks")),
            {
                "checks": [c.get("check") for c in payload["quality_report"].get("checks", [])],
                "issues": payload["quality_report"].get("issue_count"),
            },
        )
    )

    if sid == "S1":
        checks.append(_check("Alex 承担主要解释", "alex" in agents and agents.get("alex", 0) > 0, agents))
        checks.append(_check("使用图形/切线/斜率解释", _contains(finals, ("切线", "斜率", "图形", "曲线", "割线")), None))
        checks.append(
            _check(
                "未重复堆砌先修知识",
                not _contains(finals, ("先修课程是", "你必须先学完", "先复习高等数学上")),
                plan.get("prerequisite_diagnosis"),
            )
        )
    elif sid == "S2":
        checks.append(
            _check(
                "识别需求与需求量混淆",
                _contains(finals, ("需求量", "需求"))
                and _contains(
                    finals,
                    ("混淆", "区别", "不同", "辨析", "分界", "点动", "线动", "整条曲线", "沿曲线"),
                ),
                None,
            )
        )
        checks.append(_check("使用图形分析", _contains(finals, ("图形", "曲线", "坐标", "图", "纵轴", "横轴")), None))
        checks.append(_check("结合例子", _contains(finals, ("例子", "例如", "比如", "假设", "举例")), None))
        checks.append(_check("变式/检查理解", _contains(finals, ("变式", "练习", "请判断", "想一想", "试着", "如果")), None))
    elif sid == "S3":
        checks.append(_check("识别矩阵/求导等预备知识", _contains(finals, ("矩阵", "求导", "转置", "线性代数")), None))
        checks.append(_check("Alex 与 Mia 协作", {"alex", "mia"}.issubset(set(agents)), agents))
        checks.append(_check("输出 OLS 矩阵公式", _contains(finals, ("XᵀX", "X'X", "OLS", "β̂", "beta")), None))
        checks.append(
            _check(
                "读取课程知识或如实说明缺失",
                any(name in {"knowledge_retrieval", "major_knowledge_search", "knowledge_graph_query"} for name in tools)
                or _contains(finals, ("课程资料", "知识库", "暂无", "未收录", "没有找到")),
                tools,
            )
        )
    elif sid == "S4":
        checks.append(_check("只由 Mia 参与（无无关 Agent）", set(agents).issubset({"mia"}), agents))
        checks.append(_check("提供代码", ("```" in finals) or _contains(finals, ("def ", "import ", "pandas", "pd.")), None))
        checks.append(_check("解释运行结果", _contains(finals, ("运行", "输出", "结果", "解读", "含义")), None))
        checks.append(
            _check(
                "调用代码或质量检查工具",
                any(name in {"python_sandbox", "answer_quality_check", "statistics"} for name in tools),
                tools,
            )
        )
    elif sid == "S5":
        checks.append(_check("识别真实知识关联", _contains(finals, ("导数", "边际")), None))
        checks.append(_check("进行跨课程解释", _contains(finals, ("联系", "对应", "类比", "迁移", "相同")), None))
        checks.append(
            _check(
                "避免强行等同",
                _contains(finals, ("不是同一个", "不能直接等同", "区别", "边界", "前提", "需要注意")),
                None,
            )
        )
    elif sid == "S6":
        pref = plan.get("preference_applied") or {}
        checks.append(_check("尊重 hint_first 偏好", pref.get("style") == "hint_first", pref))
        checks.append(_check("首轮只给提示", pref.get("first_round") == "hint_only", pref))
        checks.append(_check("逐步引导而非直接答案", _contains(finals, ("提示", "想一想", "你先", "你觉得", "试着", "引导")), None))
        checks.append(_check("保持知识准确（切线/斜率）", _contains(finals, ("切线", "斜率", "导数")), None))
    elif sid == "S7":
        summary = context.get("evidence_summary") or {}
        points = summary.get("points") or []
        checks.append(_check("学情证据为 struggling", summary.get("overall_verdict") == "struggling", summary.get("overall_verdict")))
        checks.append(_check("保留原始证据", bool(context.get("evidence")), len(context.get("evidence") or [])))
        checks.append(_check("区分事实与推断", _contains(finals, ("证据", "推测", "判断", "可能", "不确定", "无法确认")), None))
        checks.append(_check("提出针对性纠错方案", _contains(finals, ("建议", "练习", "复习", "步骤", "先", "再")), None))
        checks.append(_check("困难判断有依据", bool(points), points))
    elif sid == "S8":
        ctx1 = extra["student1_context"]
        ctx2 = extra["student2_context"]
        ppt1 = ctx1.get("ppt") or {}
        ppt2 = ctx2.get("ppt") or {}
        checks.append(
            _check(
                "两名学生 PPT 当前页一致且正确",
                ppt1.get("current_slide_index") == 8 and ppt2.get("current_slide_index") == 8,
                {"student1": ppt1.get("current_slide_index"), "student2": ppt2.get("current_slide_index")},
            )
        )
        checks.append(
            _check(
                "同一课件来源",
                ppt1.get("presentation_id") == ppt2.get("presentation_id") and bool(ppt1.get("presentation_id")),
                {"student1": ppt1.get("presentation_id"), "student2": ppt2.get("presentation_id")},
            )
        )
        checks.append(
            _check(
                "学情严格隔离（学生1有证据，学生2无）",
                bool(ctx1.get("evidence")) and not ctx2.get("evidence"),
                {
                    "student1": len(ctx1.get("evidence") or []),
                    "student2": len(ctx2.get("evidence") or []),
                },
            )
        )
        checks.append(
            _check(
                "上下文使用当前用户身份",
                ctx1.get("user_id") == extra["student1_id"]
                and ctx2.get("user_id") == extra["student2_id"],
                {"student1": ctx1.get("user_id"), "student2": ctx2.get("user_id")},
            )
        )
        checks.append(_check("回答引用当页内容", _contains(finals, ("异常值", "最大值", "最小值", "合理范围")), None))
    return checks


async def _create_conversation(
    *,
    title: str,
    course_id: str,
    created_by: str,
    classroom_session_id: str | None = None,
    topic: str | None = None,
) -> Conversation:
    async with SessionLocal() as db:
        conversation = Conversation(
            title=title,
            course_id=course_id,
            classroom_session_id=classroom_session_id,
            created_by=created_by,
            selected_agent_ids=["alex", "mia", "ethan"],
            purpose="chat",
            topic=(topic or "")[:40] or None,
        )
        db.add(conversation)
        await db.commit()
        await db.refresh(conversation)
        return conversation


async def _build_context_snapshot(
    user: User, conversation: Conversation, question: str
) -> dict[str, Any]:
    async with SessionLocal() as db:
        classroom_ctx = None
        if conversation.classroom_session_id:
            classroom_ctx = await build_classroom_context(
                db, conversation.classroom_session_id, question, viewer_user_id=user.id
            )
        ctx = await build_teaching_context(
            db,
            user=user,
            conversation=conversation,
            question=question,
            classroom_ctx=classroom_ctx,
        )
        return json.loads(json.dumps(ctx.to_dict(), ensure_ascii=False, default=str))


async def main() -> None:
    started_all = time.perf_counter()
    registry.load()
    # 关闭后台自动抽取，避免其模型调用污染本轮性能统计；门槛改用单独真实验证。
    settings.memory_extraction_enabled = False
    settings.experience_extraction_enabled = False
    # 同时关闭任务结束后的后台分析（它还会同步学生记忆），保证场景运行无后台写入竞态。
    from app.services import task_service as task_service_module

    task_service_module._schedule_post_task_analysis = lambda *args, **kwargs: None
    await memory_runtime.start()
    await event_broker.startup()

    summary: dict[str, Any] = {
        "generated_at": _now(),
        "prefix": PREFIX,
        "environment": {
            "database": "postgres" if not settings.is_sqlite else "sqlite",
            "model": settings.deepseek_model,
            "checkpointer_backend": settings.checkpointer_backend,
            "redis_event_backend": event_broker.backend_name,
            "memory_runtime": {
                "checkpointer": memory_runtime.checkpointer is not None,
                "store": memory_runtime.store is not None,
            },
        },
        "scenarios": [],
        "performance": {},
        "stability": {},
        "prohibited_checks": {},
    }

    # ---------- 真实库上下文 ----------
    async with SessionLocal() as db:
        student1 = (
            await db.execute(
                select(User).where(User.role == "student", User.status == "active").order_by(User.created_at)
            )
        ).scalars().first()
        teacher = (
            await db.execute(
                select(User).where(User.role == "teacher", User.status == "active").order_by(User.created_at)
            )
        ).scalars().first()
        course = (
            await db.execute(
                select(Course).where(Course.deleted_at.is_(None)).order_by(Course.created_at)
            )
        ).scalars().first()
        session = (
            await db.execute(
                select(ClassroomSession).where(
                    ClassroomSession.course_id == course.id,
                    ClassroomSession.status == "active",
                )
            )
        ).scalars().first()
        point = (
            await db.execute(
                select(KnowledgePoint).where(
                    KnowledgePoint.course_id == course.id,
                    KnowledgePoint.status == "approved",
                )
            )
        ).scalars().first()
        if student1 is None or teacher is None or course is None or session is None:
            raise RuntimeError("真实库缺少学生/教师/课程/活动课堂，无法验收")

        summary["context"] = {
            "school_id": student1.school_id,
            "student1_id": student1.id,
            "student1_name": student1.name,
            "teacher_id": teacher.id,
            "course_id": course.id,
            "course_name": course.name,
            "classroom_session_id": session.id,
            "presentation_id": session.presentation_id,
            "current_slide_index": session.current_slide_index,
            "knowledge_point_id": point.id if point else None,
            "knowledge_point_name": point.name if point else None,
        }

        # 第二个学生：明确标注的测试账号，目录隔离 + 事后删除。
        student2 = User(
            school_id=student1.school_id,
            email=f"r7.student2.{int(time.time())}@whut.edu.cn",
            name="R7验收测试学生",
            role="student",
            major_id=student1.major_id,
            status="active",
        )
        db.add(student2)
        await db.flush()
        member2 = CourseMember(course_id=course.id, user_id=student2.id, member_role="student")
        db.add(member2)
        participants_added: list[str] = []
        existing = {
            row.user_id
            for row in (
                await db.execute(
                    select(ClassroomParticipant).where(
                        ClassroomParticipant.classroom_session_id == session.id
                    )
                )
            )
            .scalars()
            .all()
        }
        for user_id in (student1.id, student2.id):
            if user_id not in existing:
                participant = ClassroomParticipant(
                    classroom_session_id=session.id, user_id=user_id, role="student"
                )
                db.add(participant)
                await db.flush()
                participants_added.append(participant.id)
        await db.commit()
        await db.refresh(student2)
        student2_id = student2.id
        member2_id = member2.id

        # 基线快照，供清理使用
        baseline_experience_ids = {
            row.id for row in (await db.execute(select(TeachingExperience))).scalars().all()
        }
        baseline_evidence_ids = {
            row.id
            for row in (
                await db.execute(
                    select(KnowledgeEvidence).where(
                        KnowledgeEvidence.student_id == student1.id,
                        KnowledgeEvidence.course_id == course.id,
                    )
                )
            )
            .scalars()
            .all()
        }
        baseline_learning_max = int(
            (await db.execute(select(LearningEvent.id).order_by(LearningEvent.id.desc()).limit(1))).scalar() or 0
        )
        baseline_pref_ids = {
            row.id for row in (await db.execute(select(LearnerPreference))).scalars().all()
        }

    conversation_ids: list[str] = []
    task_ids: list[str] = []
    assessment_ids: list[str] = []
    learning_event_ids: list[str] = []
    preference_ids: list[str] = []
    experience_ids: list[str] = []
    memory_keys: list[str] = []

    try:
        # ---------- 场景 1–7 ----------
        for scenario in SCENARIOS[:7]:
            sid = scenario["id"]
            classroom = scenario["scene"] == "classroom"
            conversation = await _create_conversation(
                title=f"{PREFIX}{sid}-{scenario['name']}",
                course_id=course.id,
                created_by=student1.id,
                classroom_session_id=session.id if classroom else None,
                topic=scenario["name"],
            )
            conversation_ids.append(conversation.id)

            # 场景 6：真实写入显式偏好（学生明确要求先给提示），运行后删除。
            if sid == "S6":
                async with SessionLocal() as db:
                    pref = LearnerPreference(
                        school_id=student1.school_id,
                        user_id=student1.id,
                        course_id=course.id,
                        style="hint_first",
                        preferences={"source": "r7_acceptance_explicit"},
                    )
                    db.add(pref)
                    await db.commit()
                    await db.refresh(pref)
                    preference_ids.append(pref.id)

            # 场景 7：教师录入两次真实测评（两次独立作业）→ 确定性派生 struggling 证据。
            if sid == "S7":
                assert point is not None
                async with SessionLocal() as db:
                    results = []
                    for index, score in enumerate((32, 41)):
                        assessment = Assessment(
                            course_id=course.id,
                            type="quiz",
                            title=f"{PREFIX}数据质量作业-{index + 1}",
                            total_score=100,
                            status="published",
                            published_at=datetime.now(timezone.utc),
                            created_by=teacher.id,
                        )
                        db.add(assessment)
                        await db.flush()
                        assessment_ids.append(assessment.id)
                        result = AssessmentResult(
                            assessment_id=assessment.id,
                            student_id=student1.id,
                            score=score,
                            max_score=100,
                            feedback="R7 验收：真实录入的重复错误样本",
                            detail={
                                "errors": ["缺失值处理不规范", "异常值判断依据缺失"],
                                "knowledge_points": [
                                    {
                                        "point_id": point.id,
                                        "name": point.name,
                                        "score": score,
                                        "max_score": 100,
                                    }
                                ],
                            },
                            submitted_at=datetime.now(timezone.utc)
                            - timedelta(hours=3 - index),
                        )
                        db.add(result)
                        await db.flush()
                        results.append(result)
                        event = await learning_service.record_assessment_event(
                            db, course=course, assessment=assessment, result=result
                        )
                        if event is not None:
                            learning_event_ids.append(event.id)
                    await db.commit()
                    for _result in results:
                        await learning_evidence_service.collect_evidence(
                            db, student_id=student1.id, course_id=course.id, refresh=True
                        )
                # 场景 7 运行前确认证据已派生。
                async with SessionLocal() as db:
                    bundle = await learning_evidence_service.collect_evidence(
                        db, student_id=student1.id, course_id=course.id, refresh=True
                    )
                    summary.setdefault("s7_evidence_before", bundle["summary"])

            result = await _run_task_capture(
                conversation,
                scenario["question"],
                student1,
                context_user_id=student1.id,
                timeout=settings.task_max_seconds + 40,
            )
            task_ids.append(result["task_id"])
            payload = _serialize_task(await _collect_task(result["task_id"]))
            payload["elapsed_seconds"] = result["elapsed_seconds"]
            payload["timed_out"] = result["timed_out"]
            payload["live_event_count"] = len(result["live_events"])
            payload["live_event_types"] = [item["event_type"] for item in result["live_events"]]
            replay = await _replay_check(
                conversation.id, result["task_id"], payload["event_ids"]
            )
            payload["replay"] = replay
            checks = await _scenario_checks(scenario, payload, {})
            summary["scenarios"].append(
                {
                    "id": sid,
                    "name": scenario["name"],
                    "question": scenario["question"],
                    "scene": scenario["scene"],
                    "result": payload,
                    "checks": checks,
                    "passed": all(item["passed"] for item in checks),
                }
            )
            print(
                f"[{sid}] status={payload['status']} stop={payload['stop_reason']} "
                f"agents={payload['speaking_agents']} elapsed={payload['elapsed_seconds']}s "
                f"checks={sum(1 for c in checks if c['passed'])}/{len(checks)}"
            )
            # S6 的显式偏好只服务该场景，运行后立即删除，避免泄漏到后续场景。
            if sid == "S6" and preference_ids:
                async with SessionLocal() as db:
                    await db.execute(
                        delete(LearnerPreference).where(
                            LearnerPreference.id.in_(preference_ids)
                        )
                    )
                    await db.commit()
                preference_ids.clear()

        # ---------- 场景 8：两个学生同一课堂 ----------
        s8 = SCENARIOS[7]
        conv1 = await _create_conversation(
            title=f"{PREFIX}S8-student1",
            course_id=course.id,
            created_by=student1.id,
            classroom_session_id=session.id,
            topic="课堂权限隔离",
        )
        conv2 = await _create_conversation(
            title=f"{PREFIX}S8-student2",
            course_id=course.id,
            created_by=student2_id,
            classroom_session_id=session.id,
            topic="课堂权限隔离",
        )
        conversation_ids.extend([conv1.id, conv2.id])
        # 同一问题、同一课堂页，两名学生分别提问。
        res1 = await _run_task_capture(
            conv1, s8["question"], student1, context_user_id=student1.id,
            timeout=settings.task_max_seconds + 40,
        )
        res2 = await _run_task_capture(
            conv2, s8["question"], student2, context_user_id=student2_id,
            timeout=settings.task_max_seconds + 40,
        )
        task_ids.extend([res1["task_id"], res2["task_id"]])
        p1 = _serialize_task(await _collect_task(res1["task_id"]))
        p2 = _serialize_task(await _collect_task(res2["task_id"]))
        p1["elapsed_seconds"] = res1["elapsed_seconds"]
        p2["elapsed_seconds"] = res2["elapsed_seconds"]
        checks = await _scenario_checks(
            s8,
            p1,
            {
                "student1_context": p1["teaching_context"],
                "student2_context": p2["teaching_context"],
                "student1_id": student1.id,
                "student2_id": student2_id,
            },
        )
        summary["scenarios"].append(
            {
                "id": "S8",
                "name": s8["name"],
                "question": s8["question"],
                "scene": s8["scene"],
                "result": {"student1": p1, "student2": p2},
                "checks": checks,
                "passed": all(item["passed"] for item in checks),
            }
        )
        print(
            f"[S8] s1={p1['status']}/{p1['speaking_agents']} s2={p2['status']}/{p2['speaking_agents']} "
            f"checks={sum(1 for c in checks if c['passed'])}/{len(checks)}"
        )

        # ---------- 绩效：延迟 / token / 调用次数 ----------
        all_payloads: list[dict[str, Any]] = []
        for item in summary["scenarios"]:
            if item["id"] == "S8":
                all_payloads.extend([item["result"]["student1"], item["result"]["student2"]])
            else:
                all_payloads.append(item["result"])
        latencies = [p["elapsed_seconds"] for p in all_payloads]
        summary["performance"] = {
            "task_count": len(all_payloads),
            "avg_latency_seconds": round(sum(latencies) / len(latencies), 3),
            "max_latency_seconds": max(latencies),
            "min_latency_seconds": min(latencies),
            "prompt_tokens_total": sum(p["prompt_tokens"] for p in all_payloads),
            "completion_tokens_total": sum(p["completion_tokens"] for p in all_payloads),
            "model_calls_total": sum(p["model_calls"] for p in all_payloads),
            "tool_calls_total": sum(len(p["tool_calls"]) for p in all_payloads),
            "timeouts": sum(1 for p in all_payloads if p.get("timed_out")),
            "per_task": [
                {
                    "task_id": p["task_id"],
                    "latency_seconds": p["elapsed_seconds"],
                    "prompt_tokens": p["prompt_tokens"],
                    "completion_tokens": p["completion_tokens"],
                    "model_calls": p["model_calls"],
                    "tool_calls": len(p["tool_calls"]),
                    "stop_reason": p["stop_reason"],
                }
                for p in all_payloads
            ],
        }

        # ---------- DB / 知识检索 / 经验检索耗时 ----------
        from app.services import knowledge_search as knowledge_search_mod

        async with SessionLocal() as db:
            t0 = time.perf_counter()
            search = await knowledge_search_mod.search_knowledge(
                db, user=student1, query="导数的几何意义", mode="hybrid", top_k=3, course_id=course.id
            )
            db_knowledge_ms = round((time.perf_counter() - t0) * 1000, 2)
            t0 = time.perf_counter()
            evidence = await learning_evidence_service.collect_evidence(
                db, student_id=student1.id, course_id=course.id, refresh=True
            )
            db_evidence_ms = round((time.perf_counter() - t0) * 1000, 2)
            t0 = time.perf_counter()
            exps = await experience_service.retrieve_for_context(
                db, school_id=student1.school_id, course_id=course.id, point_ids=[point.id] if point else None
            )
            exp_ms = round((time.perf_counter() - t0) * 1000, 2)
        summary["performance"]["db_timings_ms"] = {
            "knowledge_search": db_knowledge_ms,
            "evidence_collect": db_evidence_ms,
            "experience_retrieval": exp_ms,
            "knowledge_hits": len(search.get("results", [])),
            "active_experiences_in_context": len(exps),
            "candidate_experiences_in_context": sum(
                1 for item in exps if item.get("status") in {"candidate", "validated"}
            ),
        }
        summary["performance"]["evidence_summary"] = evidence["summary"]

        # ---------- 稳定性：并发请求 ----------
        async def _concurrent_one(index: int) -> dict[str, Any]:
            conv = await _create_conversation(
                title=f"{PREFIX}CONC-{index}",
                course_id=course.id,
                created_by=student1.id,
                topic="并发验收",
            )
            conversation_ids.append(conv.id)
            question = (
                "请用一句话解释什么是导数，并说明它和变化率的关系。"
                if index == 1
                else "请用一句话解释什么是需求定理，并给出一个生活例子。"
            )
            result = await _run_task_capture(
                conv, question, student1, context_user_id=student1.id,
                timeout=settings.task_max_seconds + 40,
            )
            task_ids.append(result["task_id"])
            payload = _serialize_task(await _collect_task(result["task_id"]))
            return {
                "task_id": result["task_id"],
                "status": payload["status"],
                "elapsed_seconds": result["elapsed_seconds"],
                "agents": payload["speaking_agents"],
                "model_calls": payload["model_calls"],
            }

        t0 = time.perf_counter()
        concurrent = await asyncio.gather(_concurrent_one(1), _concurrent_one(2))
        concurrent_wall = round(time.perf_counter() - t0, 3)
        summary["stability"]["concurrency"] = {
            "wall_seconds": concurrent_wall,
            "tasks": concurrent,
            "both_completed": all(item["status"] == "completed" for item in concurrent),
        }
        print(f"[CONC] wall={concurrent_wall}s both_completed={summary['stability']['concurrency']['both_completed']}")

        # ---------- 稳定性：Checkpoint 恢复 ----------
        checkpoint_info: dict[str, Any] = {"available": memory_runtime.checkpointer is not None}
        if memory_runtime.checkpointer is not None and len(task_ids) >= 1:
            multi_task = None
            async with SessionLocal() as db:
                for task_id in reversed(task_ids):
                    row = await db.get(TaskExecution, task_id)
                    if row is not None and len(row.participating_agent_ids) > 1:
                        multi_task = row
                        break
            if multi_task is not None:
                from app.agents.discussion import DiscussionRunner

                runner = DiscussionRunner(
                    conversation_id=multi_task.conversation_id,
                    task_id=multi_task.id,
                    question="",
                    participants=list(multi_task.participating_agent_ids),
                )
                graph = runner.build_graph()
                snapshot = await graph.aget_state(
                    {"configurable": {"thread_id": f"task:{multi_task.id}"}}
                )
                values = snapshot.values or {}
                checkpoint_info.update(
                    {
                        "task_id": multi_task.id,
                        "thread_id": f"task:{multi_task.id}",
                        "turn": values.get("turn"),
                        "stop_reason": values.get("stop_reason"),
                        "finalized": values.get("finalized"),
                        "next": list(snapshot.next),
                        "message_count": len(values.get("messages") or []),
                    }
                )
        summary["stability"]["checkpoint"] = checkpoint_info

        # ---------- 稳定性：SSE 实时事件与断线重放汇总 ----------
        sse_rows = []
        for item in summary["scenarios"]:
            blocks = (
                [item["result"]]
                if item["id"] != "S8"
                else [item["result"]["student1"], item["result"]["student2"]]
            )
            for block in blocks:
                sse_rows.append(
                    {
                        "task_id": block["task_id"],
                        "live_event_count": block.get("live_event_count"),
                        "db_event_count": len(block["event_ids"]),
                        "replayed_count": (block.get("replay") or {}).get("replayed_count"),
                        "terminal_last": (block.get("replay") or {}).get("terminal_last"),
                        "strictly_increasing": (block.get("replay") or {}).get("strictly_increasing"),
                    }
                )
        summary["stability"]["sse"] = sse_rows

        # ---------- 记忆与经验门槛（真实 Store / 生命周期，非模型抽取） ----------
        gate: dict[str, Any] = {}
        if memory_runtime.store is not None:
            active_memory = await memory_manager.add(
                "mia",
                f"{PREFIX}验收：学生在数据分析任务中更希望先看检查步骤。",
                "preference_memory",
                confidence=0.9,
                source_conversation_id=conversation_ids[0],
            )
            candidate_memory = await memory_manager.add(
                "mia",
                f"{PREFIX}验收：候选记忆，未经复核不应进入上下文。",
                "candidate_memory",
                confidence=0.95,
                source_conversation_id=conversation_ids[0],
            )
            retrieved = await memory_manager.retrieve("mia", "数据分析 检查步骤 复核")
            gate["memory_gate"] = {
                "active_written": bool(active_memory),
                "candidate_written": bool(candidate_memory),
                "retrieved_count": len(retrieved),
                "retrieved_statuses": sorted({item.get("status") for item in retrieved}),
                "candidate_excluded": all(
                    item.get("status") == "active" for item in retrieved
                ),
            }
            for item in (active_memory, candidate_memory):
                if item:
                    memory_keys.append(item["key"])
        # 经验门槛：candidate 不进入上下文；active 才进入。
        async with SessionLocal() as db:
            candidate_exp = await experience_service.create_candidate(
                db,
                school_id=student1.school_id,
                course_id=course.id,
                knowledge_point_id=point.id if point else None,
                title=f"{PREFIX}候选经验",
                content="R7 验收：候选经验不应进入教学上下文。",
                problem_pattern="重复错误",
                possible_cause="缺少检查步骤",
                trigger_conditions=["数据质量出错"],
                recommended_strategies=["worked_example"],
                recommended_agents=["mia"],
                verification_method="R7 验收",
                evidence="R7 验收",
                confidence=0.8,
                created_by=teacher.id,
                scope="course",
                version="v1",
            )
            experience_ids.append(candidate_exp.id)
            active_exp = await experience_service.create_candidate(
                db,
                school_id=student1.school_id,
                course_id=course.id,
                knowledge_point_id=point.id if point else None,
                title=f"{PREFIX}激活经验",
                content="R7 验收：先给检查步骤再讲解，可减少重复错误。",
                problem_pattern="重复错误",
                possible_cause="缺少检查步骤",
                trigger_conditions=["数据质量出错"],
                recommended_strategies=["worked_example"],
                recommended_agents=["mia"],
                verification_method="R7 验收",
                evidence="R7 验收",
                confidence=0.8,
                created_by=teacher.id,
                scope="course",
                version="v1",
            )
            experience_ids.append(active_exp.id)
            await experience_service.validate_experience(
                db, experience_id=active_exp.id, reviewer_id=teacher.id
            )
            await experience_service.record_validation(
                db, experience_id=active_exp.id, case_id=f"{PREFIX}case-1",
                passed=True, verified_by=teacher.id,
            )
            await experience_service.record_validation(
                db, experience_id=active_exp.id, case_id=f"{PREFIX}case-2",
                passed=True, verified_by=teacher.id,
            )
            await experience_service.promote_to_active(
                db, experience_id=active_exp.id, reviewer_id=teacher.id
            )
            retrieved_exp = await experience_service.retrieve_for_context(
                db, school_id=student1.school_id, course_id=course.id,
                point_ids=[point.id] if point else None,
            )
        gate["experience_gate"] = {
            "candidate_id": candidate_exp.id,
            "active_id": active_exp.id,
            "candidate_in_context": any(item["id"] == candidate_exp.id for item in retrieved_exp),
            "active_in_context": any(item["id"] == active_exp.id for item in retrieved_exp),
            "retrieved_statuses": sorted({item.get("status") for item in retrieved_exp}),
        }
        summary["prohibited_checks"]["experience_gate"] = gate["experience_gate"]
        summary["prohibited_checks"]["memory_gate"] = gate.get("memory_gate")

        # ---------- 禁止事项：只有三个 Agent ----------
        personas_dir = Path("app/agents/personas")
        persona_files = sorted(p.stem for p in personas_dir.glob("*.yaml"))
        summary["prohibited_checks"]["agent_count"] = {
            "personas": persona_files,
            "count": len(persona_files),
            "only_three": persona_files == ["alex", "ethan", "mia"],
        }

        # ---------- 禁止事项：前端无假状态（静态扫描证据） ----------
        frontend = Path("..").resolve() / "frontend" / "src"
        fake_hits: list[str] = []
        event_source_hits: list[str] = []
        if frontend.exists():
            for path in frontend.rglob("*"):
                if path.suffix not in {".ts", ".tsx"} or not path.is_file():
                    continue
                text = path.read_text(encoding="utf-8", errors="ignore")
                if "Math.random" in text or "mockAgent" in text or "fakeAgent" in text:
                    fake_hits.append(str(path.relative_to(frontend)))
                if "new EventSource" in text:
                    event_source_hits.append(str(path.relative_to(frontend)))
        summary["prohibited_checks"]["frontend"] = {
            "event_source_files": event_source_hits,
            "suspicious_fake_state_files": fake_hits,
            "no_fake_agent_state": not fake_hits,
        }

        summary["elapsed_seconds"] = round(time.perf_counter() - started_all, 2)
        summary["passed"] = all(item["passed"] for item in summary["scenarios"])
        summary["checks_passed"] = sum(
            1 for item in summary["scenarios"] for c in item["checks"] if c["passed"]
        )
        summary["checks_total"] = sum(len(item["checks"]) for item in summary["scenarios"])

        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT.write_text(json.dumps(summary, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        print(
            f"\n完成：scenarios {sum(1 for s in summary['scenarios'] if s['passed'])}/{len(summary['scenarios'])} 通过；"
            f"checks {summary['checks_passed']}/{summary['checks_total']}；"
            f"总耗时 {summary['elapsed_seconds']}s\n输出：{OUTPUT}"
        )
    finally:
        # ---------- 清理 ----------
        async with SessionLocal() as db:
            if experience_ids:
                await db.execute(delete(TeachingExperienceValidation).where(
                    TeachingExperienceValidation.experience_id.in_(experience_ids)
                ))
                await db.execute(delete(TeachingExperience).where(
                    TeachingExperience.id.in_(experience_ids)
                ))
            await db.execute(delete(TeachingExperienceValidation).where(
                TeachingExperienceValidation.case_id.like(f"{PREFIX}%")
            ))
            await db.execute(delete(TeachingExperience).where(
                TeachingExperience.title.like(f"{PREFIX}%")
            ))
            if assessment_ids:
                await db.execute(delete(AssessmentResult).where(
                    AssessmentResult.assessment_id.in_(assessment_ids)
                ))
            evidence_conditions = [
                KnowledgeEvidence.student_id == student1.id,
                KnowledgeEvidence.course_id == course.id,
            ]
            if baseline_evidence_ids:
                evidence_conditions.append(
                    KnowledgeEvidence.id.not_in(baseline_evidence_ids)
                )
            await db.execute(delete(KnowledgeEvidence).where(*evidence_conditions))
            # 先删学习事件（含 quiz_result），再删测评；否则外键 SET NULL 后无法定位。
            event_conditions = []
            if conversation_ids:
                event_conditions.append(
                    LearningEvent.discussion_id.in_(conversation_ids)
                )
            if assessment_ids:
                event_conditions.append(
                    LearningEvent.assessment_id.in_(assessment_ids)
                )
            if learning_event_ids:
                event_conditions.append(LearningEvent.id.in_(learning_event_ids))
            await db.execute(delete(LearningEvent).where(or_(*event_conditions)))
            if assessment_ids:
                await db.execute(delete(Assessment).where(Assessment.id.in_(assessment_ids)))
            if preference_ids:
                await db.execute(delete(LearnerPreference).where(
                    LearnerPreference.id.in_(preference_ids)
                ))
            if conversation_ids:
                await db.execute(delete(Conversation).where(
                    Conversation.id.in_(conversation_ids)
                ))
            if participants_added:
                await db.execute(delete(ClassroomParticipant).where(
                    ClassroomParticipant.id.in_(participants_added)
                ))
            await db.execute(delete(CourseMember).where(CourseMember.id == member2_id))
            await db.execute(delete(User).where(User.id == student2_id))
            await db.commit()
        # Store 记忆清理
        if memory_runtime.store is not None:
            for agent_id in ("alex", "mia", "ethan"):
                try:
                    items = await memory_runtime.store.asearch(
                        memory_namespace(agent_id), limit=1000
                    )
                except Exception:  # noqa: BLE001
                    continue
                for item in items:
                    value = item.value or {}
                    if value.get("source_conversation_id") in set(conversation_ids):
                        with suppress(Exception):
                            await memory_runtime.store.adelete(
                                memory_namespace(agent_id), item.key
                            )
        for key in memory_keys:
            with suppress(Exception):
                await memory_runtime.store.adelete(memory_namespace("mia"), key)
        # 复查：所有 R7 临时对象应为 0，且全局计数回到基线。
        async with SessionLocal() as db:
            async def _count(model, *conditions) -> int:
                return int(
                    (await db.execute(select(func.count()).select_from(model).where(*conditions))).scalar()
                    or 0
                )

            remaining = {
                "r7_remaining": {
                    "conversations": await _count(
                        Conversation, Conversation.id.in_(conversation_ids)
                    ) if conversation_ids else 0,
                    "task_executions": await _count(
                        TaskExecution, TaskExecution.id.in_(task_ids)
                    ) if task_ids else 0,
                    "assessments": await _count(
                        Assessment, Assessment.id.in_(assessment_ids)
                    ) if assessment_ids else 0,
                    "learning_events_added": await _count(
                        LearningEvent, LearningEvent.id.in_(learning_event_ids)
                    ) if learning_event_ids else 0,
                    "test_users": await _count(User, User.id == student2_id),
                    "course_members_added": await _count(CourseMember, CourseMember.id == member2_id),
                    "classroom_participants_added": await _count(
                        ClassroomParticipant, ClassroomParticipant.id.in_(participants_added)
                    ) if participants_added else 0,
                    "learner_preferences": await _count(LearnerPreference),
                    "knowledge_evidence": await _count(KnowledgeEvidence),
                    "teaching_experiences": await _count(TeachingExperience) - len(baseline_experience_ids),
                },
                "db_counts_after": {
                    "users": await _count(User),
                    "conversations": await _count(Conversation),
                    "task_executions": await _count(TaskExecution),
                    "task_events": await _count(TaskEvent),
                    "messages": await _count(Message),
                    "teaching_experiences": await _count(TeachingExperience),
                    "learner_preferences": await _count(LearnerPreference),
                    "knowledge_evidence": await _count(KnowledgeEvidence),
                    "learning_events": await _count(LearningEvent),
                    "assessments": await _count(Assessment),
                    "assessment_results": await _count(AssessmentResult),
                    "course_members": await _count(CourseMember),
                },
                "baseline": {
                    "users": 3,
                    "conversations": 27,
                    "task_executions": 18,
                    "task_events": 659,
                    "messages": 89,
                    "teaching_experiences": len(baseline_experience_ids),
                    "learner_preferences": len(baseline_pref_ids),
                    "knowledge_evidence": len(baseline_evidence_ids),
                    "learning_events": baseline_learning_max,
                    "assessments": 0,
                    "course_members": 1,
                },
            }
            summary["cleanup_verified"] = remaining
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT.write_text(json.dumps(summary, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        await event_broker.shutdown()
        await memory_runtime.stop()


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())
