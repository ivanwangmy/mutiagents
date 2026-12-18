from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.discussion import DiscussionRunner
from app.agents.executor import AgentExecutor
from app.agents.registry import registry
from app.core.config import settings
from app.core.logging import get_logger
from app.db.session import SessionLocal
from app.events import event_broker
from app.memory.experience import experience_manager
from app.memory.manager import memory_manager
from app.memory.student import student_memory_manager
from app.model.base import ModelError
from app.models import Conversation, Message, TaskExecution, User
from app.security.roles import STUDENT
from app.services import conversation_service
from app.services.classroom_context import (
    ClassroomContext,
    build_classroom_context,
    render_context_block,
)
from app.services.citation import verify_citation
from app.services.design_context import (
    build_course_design_context,
    render_design_context_block,
)
from app.services.teaching_context import TeachingContext, build_teaching_context
from app.services.teaching_planner import PlanningInput, safe_plan_teaching
from app.utils.tokens import estimate_tokens

logger = get_logger(__name__)
executor = AgentExecutor()

_running: dict[str, asyncio.Task] = {}


@asynccontextmanager
async def _session_scope(db: AsyncSession | None = None) -> AsyncIterator[AsyncSession]:
    """允许调用方传入已有 session；缺省时保持原有 SessionLocal 行为。"""
    if db is not None:
        yield db
        return
    async with SessionLocal() as session:
        yield session


class TaskConflictError(RuntimeError):
    pass


async def create_task_and_message(
    conversation: Conversation,
    content: str,
    context_user_id: str | None = None,
    db: AsyncSession | None = None,
) -> tuple[TaskExecution, Message]:
    """创建用户消息与任务记录，支持 1–3 个 Agent 参与者。

    context_user_id 记录提问者，课堂自由翻页模式下用于确定 Agent 读取谁的个人阅读页。
    """
    agent_ids = registry.validate_participants(conversation.selected_agent_ids)
    if not 1 <= len(agent_ids) <= 3:
        raise TaskConflictError("参与者数量必须在 1 到 3 之间")

    async with _session_scope(db) as session:
        user_message = Message(
            conversation_id=conversation.id,
            sender_type="user",
            sender_agent_id=None,
            message_type="question",
            content=content,
        )
        session.add(user_message)
        await session.flush()

        # P0 隐私修复：消息产生时写入归属快照，供教师端学情按 visibility 排除私聊。
        # 局部导入避免与 learning_data_service 形成模块级循环依赖。
        from app.models import MessageLearningContext
        from app.services.learning_data_service import snapshot_message_context

        visibility = getattr(conversation, "visibility", None)
        effective_visibility = visibility if visibility is not None else "private"
        student_id: str | None = None
        if context_user_id:
            user_row = await session.get(User, context_user_id)
            if user_row is not None and user_row.role == STUDENT:
                student_id = context_user_id
        await snapshot_message_context(
            session,
            message_id=user_message.id,
            sender_kind="user",
            student_id=student_id,
            course_id=getattr(conversation, "course_id", None),
            classroom_session_id=getattr(conversation, "classroom_session_id", None),
            visibility=effective_visibility,
            source_kind="message",
        )

        task = TaskExecution(
            conversation_id=conversation.id,
            user_message_id=user_message.id,
            participating_agent_ids=agent_ids,
            context_user_id=context_user_id,
            status="pending",
        )
        session.add(task)
        await session.commit()
        await session.refresh(task)
        await session.refresh(user_message)
        return task, user_message


def start_task(
    task_id: str,
    resume: bool = False,
    explicit_classroom_context: dict | None = None,
) -> None:
    if task_id in _running:
        return
    task = asyncio.create_task(
        run_task(task_id, resume=resume, explicit_classroom_context=explicit_classroom_context)
    )
    _running[task_id] = task
    task.add_done_callback(lambda _t: _running.pop(task_id, None))


async def resume_task(task_id: str) -> bool:
    """从 Checkpointer 断点恢复被停止/失败的任务。"""
    async with SessionLocal() as session:
        task = await session.get(TaskExecution, task_id)
        if task is None or task.status not in {"stopped", "failed"}:
            return False
        task.status = "pending"
        task.error = None
        task.finished_at = None
        await session.commit()
    start_task(task_id, resume=True)
    return True


async def stop_task(task_id: str) -> bool:
    task = _running.get(task_id)
    if task is None or task.done():
        return False
    task.cancel()
    return True


async def _load_task(session, task_id: str) -> TaskExecution | None:
    return await session.get(TaskExecution, task_id)


async def run_task(
    task_id: str, resume: bool = False, explicit_classroom_context: dict | None = None
) -> None:
    from app.model.diagnostics import capture_model_calls
    from app.core.knowledge_trace import capture_knowledge_calls

    with capture_model_calls() as attempts, capture_knowledge_calls() as knowledge:
        try:
            if explicit_classroom_context is None:
                await _run_task_with_diagnostics(task_id, resume)
            else:
                await _run_task_with_diagnostics(
                    task_id, resume, explicit_classroom_context=explicit_classroom_context
                )
        finally:
            if attempts or knowledge.calls:
                try:
                    async with SessionLocal() as session:
                        task = await session.get(TaskExecution, task_id)
                        conversation_id = task.conversation_id if task else None
                    if conversation_id:
                        for event_type, payload in (
                            ("model_call_diagnostics", {"attempts": attempts}),
                            ("knowledge_retrieval_diagnostics", {"calls": knowledge.calls}),
                        ):
                            if not any(payload.values()):
                                continue
                            record = await event_broker.emit(event_type, conversation_id=conversation_id,
                                task_id=task_id, payload=payload)
                            if record is None:
                                logger.warning("diagnostics_persistence_failed task=%s type=%s", task_id, event_type)
                except Exception as exc:  # Diagnostics must not mask the original failure.
                    logger.warning("model_diagnostics_persistence_failed task=%s attempts=%d error_type=%s",
                                   task_id, len(attempts), type(exc).__name__)


async def _run_task_with_diagnostics(
    task_id: str, resume: bool = False, explicit_classroom_context: dict | None = None
) -> None:
    multi: (
        tuple[
            str,
            list[str],
            str,
            bool,
            str | None,
            set[int] | None,
            dict | None,
            dict | None,
        ]
        | None
    ) = None
    async with SessionLocal() as session:
        task = await _load_task(session, task_id)
        if task is None:
            return
        conversation = await session.get(Conversation, task.conversation_id)
        if conversation is None:
            task.status = "failed"
            task.error = "对话不存在"
            task.finished_at = datetime.now(timezone.utc)
            await session.commit()
            return

        task.status = "running"
        await session.commit()

        participants = list(task.participating_agent_ids)
        result = await session.execute(
            select(Message)
            .where(Message.conversation_id == task.conversation_id)
            .order_by(Message.created_at.asc())
        )
        messages = list(result.scalars().all())
        user_message = next((m for m in messages if m.id == task.user_message_id), None)
        question = user_message.content if user_message else ""

        # 课堂上下文：为该次提问快照课件页，注入提示词并作为引用白名单。
        # 自由翻页模式下按提问者解析其个人阅读页；恢复任务时复用原快照。
        classroom_ctx: ClassroomContext | None = None
        ctx_block: str | None = None
        ctx_pages: set[int] | None = None
        if explicit_classroom_context:
            classroom_ctx = ClassroomContext.from_dict(explicit_classroom_context)
        elif conversation.classroom_session_id:
            if resume and task.classroom_context:
                classroom_ctx = ClassroomContext.from_dict(task.classroom_context)
            else:
                classroom_ctx = await build_classroom_context(
                    session,
                    conversation.classroom_session_id,
                    question,
                    viewer_user_id=task.context_user_id,
                )
        if classroom_ctx is not None:
            if explicit_classroom_context or not (resume and task.classroom_context):
                task.classroom_context = classroom_ctx.to_dict()
                await session.commit()
            ctx_block = render_context_block(classroom_ctx)
            ctx_pages = set(classroom_ctx.available_pages)
        elif conversation.purpose == "design" and conversation.course_id:
            # 课程设计讨论：注入真实课程事实与教师模式约束，不做课件页码门控。
            design_ctx = await build_course_design_context(session, conversation)
            if design_ctx is not None:
                ctx_block = render_design_context_block(design_ctx)

        # 教学上下文：课程/培养方案/知识点/证据快照，持久化供恢复与审计。
        # 装配失败不阻塞回答，但会记录真实异常。
        teaching_ctx: TeachingContext | None = None
        if resume and task.teaching_context:
            teaching_ctx = TeachingContext.from_dict(task.teaching_context)
        elif conversation.course_id:
            from app.models import User

            user_id = task.context_user_id or getattr(conversation, "created_by", None)
            user = await session.get(User, user_id) if user_id else None
            if user is not None:
                try:
                    teaching_ctx = await build_teaching_context(
                        session,
                        user=user,
                        conversation=conversation,
                        question=question,
                        classroom_ctx=classroom_ctx,
                        subject_student_id=task.context_user_id,
                        task_id=task.id,
                    )
                    task.teaching_context = teaching_ctx.to_dict()
                    await session.commit()
                except Exception:  # pragma: no cover - 防御性记录
                    logger.exception(
                        "教学上下文装配失败 task=%s conversation=%s",
                        task.id,
                        task.conversation_id,
                    )

        # 教学计划：规则决策，持久化后供调度与审计复用；恢复任务直接复用快照。
        plan_payload: dict | None = None
        if resume and task.teaching_plan:
            plan_payload = dict(task.teaching_plan)
        else:
            scene = (
                "classroom"
                if conversation.classroom_session_id
                else "design" if conversation.purpose == "design" else "discussion"
            )
            plan = safe_plan_teaching(
                PlanningInput(
                    question=question,
                    participants=participants,
                    preference=teaching_ctx.preference if teaching_ctx else {},
                    knowledge_points=teaching_ctx.knowledge_points if teaching_ctx else [],
                    evidence_summary=teaching_ctx.evidence_summary if teaching_ctx else {},
                    profile=teaching_ctx.profile if teaching_ctx else None,
                    prerequisites=teaching_ctx.prerequisites if teaching_ctx else [],
                    candidate_prerequisites=(
                        teaching_ctx.candidate_relations if teaching_ctx else []
                    ),
                    enrolled_course_ids=(
                        teaching_ctx.enrolled_course_ids if teaching_ctx else None
                    ),
                    course_names=(
                        [teaching_ctx.course["name"]]
                        if teaching_ctx and teaching_ctx.course
                        else []
                    ),
                    scene=scene,
                    ppt=teaching_ctx.ppt if teaching_ctx else None,
                )
            )
            plan_payload = plan.to_dict()
            task.teaching_plan = plan_payload
            await session.commit()
            await event_broker.emit(
                "teaching_plan_ready",
                conversation_id=task.conversation_id,
                task_id=task.id,
                payload={
                    "plan_id": plan.plan_id,
                    "problem_type": plan.problem_type,
                    "depth": plan.depth,
                    "strategies": list(plan.strategies),
                    "agents": [item["agent_id"] for item in plan.agents],
                    "fallback": plan.fallback,
                    "scheduler_fallback": plan.scheduler_fallback,
                },
            )

        await event_broker.emit(
            "task_started",
            conversation_id=task.conversation_id,
            task_id=task.id,
            payload={
                "participants": participants,
                "mode": "multi" if len(participants) > 1 else "single",
                "resumed": resume,
                # 仅当后端确实绑定了课件页时才下发，前端据此展示“本轮参考”。
                "classroom_context": (
                    {
                        "current_slide_index": classroom_ctx.current_slide_index,
                        "context_scope": classroom_ctx.context_scope,
                        "navigation_mode": classroom_ctx.navigation_mode,
                        "page_context_version": classroom_ctx.page_context_version,
                    }
                    if classroom_ctx is not None
                    else None
                ),
            },
        )

        if len(participants) > 1:
            multi = (
                task.conversation_id,
                participants,
                question,
                resume,
                ctx_block,
                ctx_pages,
                plan_payload,
                teaching_ctx.to_dict() if teaching_ctx is not None else None,
            )
        else:
            agent_id = participants[0]
            profile = registry.get(agent_id)
            history = [m for m in messages if m.id != task.user_message_id]

            await event_broker.emit(
                "agent_started",
                conversation_id=task.conversation_id,
                task_id=task.id,
                agent_id=agent_id,
                payload={
                    "name": profile.name,
                    "role_label": profile.role_label,
                    "avatar": profile.avatar,
                    "theme_color": profile.theme_color,
                },
            )
            await event_broker.emit(
                "agent_status_changed",
                conversation_id=task.conversation_id,
                task_id=task.id,
                agent_id=agent_id,
                payload={"status": "thinking", "detail": "正在思考"},
            )

            try:
                response, _, meta = await executor.run(
                    profile,
                    question,
                    history,
                    task_id=task.id,
                    conversation_id=task.conversation_id,
                    resume=resume,
                    classroom_context_block=ctx_block,
                )
                # 课堂引用门控（单 Agent 路径）：非法引用不发布、仅发事件。
                if ctx_pages is not None:
                    verdict = verify_citation(response.content, ctx_pages)
                    if not verdict.ok:
                        await event_broker.emit(
                            "citation_rejected",
                            conversation_id=task.conversation_id,
                            task_id=task.id,
                            agent_id=agent_id,
                            payload={
                                "attempted_citations": verdict.attempted,
                                "available_pages": verdict.available,
                                "invalid_citations": verdict.invalid,
                                "reason": verdict.reason,
                                "message_type": "response",
                            },
                        )
                        task.status = "completed"
                        task.stop_reason = "citation_rejected"
                        task.message_count = 0
                        task.model_calls += meta["model_calls"]
                        task.prompt_tokens += response.usage.prompt_tokens
                        task.completion_tokens += response.usage.completion_tokens
                        task.finished_at = datetime.now(timezone.utc)
                        await session.commit()
                        await event_broker.emit(
                            "task_completed",
                            conversation_id=task.conversation_id,
                            task_id=task.id,
                            payload={
                                "stop_reason": "citation_rejected",
                                "turns": 0,
                                "messages": 0,
                                "model_calls": meta["model_calls"],
                                "prompt_tokens": response.usage.prompt_tokens,
                                "completion_tokens": response.usage.completion_tokens,
                                "participants": [agent_id],
                            },
                        )
                        _schedule_post_task_analysis(
                            task.id, task.conversation_id, [agent_id], question
                        )
                        return
                assistant_message = Message(
                    conversation_id=task.conversation_id,
                    task_id=task.id,
                    sender_type="agent",
                    sender_agent_id=profile.id,
                    message_type="response",
                    content=response.content,
                    meta={
                        "model": response.model,
                        "usage": {
                            "prompt_tokens": response.usage.prompt_tokens,
                            "completion_tokens": response.usage.completion_tokens,
                        },
                        "finish_reason": response.finish_reason,
                        "tool_rounds": meta["tool_rounds"],
                        "tool_calls": meta["tool_log"],
                        "memory_keys": meta.get("memory_keys") or [],
                        "experience_ids": meta.get("experience_ids") or [],
                    },
                )
                session.add(assistant_message)
                task.status = "completed"
                task.stop_reason = "finish"
                task.turn_count = 1
                task.message_count = 1
                task.model_calls += meta["model_calls"]
                task.prompt_tokens += response.usage.prompt_tokens
                task.completion_tokens += response.usage.completion_tokens
                task.finished_at = datetime.now(timezone.utc)
                await session.commit()
                await event_broker.emit(
                    "agent_status_changed",
                    conversation_id=task.conversation_id,
                    task_id=task.id,
                    agent_id=agent_id,
                    payload={"status": "speaking", "detail": "正在发言"},
                )
                await event_broker.emit(
                    "agent_message",
                    conversation_id=task.conversation_id,
                    task_id=task.id,
                    agent_id=agent_id,
                    payload={
                        "message": conversation_service.to_message_out(
                            assistant_message
                        ).model_dump(mode="json")
                    },
                )
                await event_broker.emit(
                    "agent_completed",
                    conversation_id=task.conversation_id,
                    task_id=task.id,
                    agent_id=agent_id,
                    payload={"status": "completed", "message_id": assistant_message.id},
                )
                await event_broker.emit(
                    "task_completed",
                    conversation_id=task.conversation_id,
                    task_id=task.id,
                    payload={
                        "stop_reason": "finish",
                        "turns": 1,
                        "messages": 1,
                        "model_calls": meta["model_calls"],
                        "prompt_tokens": response.usage.prompt_tokens,
                        "completion_tokens": response.usage.completion_tokens,
                        "participants": [agent_id],
                    },
                )
                logger.info(
                    "任务完成：task=%s agent=%s model_calls=%s tool_rounds=%s tokens=%s+%s",
                    task.id,
                    agent_id,
                    meta["model_calls"],
                    meta["tool_rounds"],
                    response.usage.prompt_tokens,
                    response.usage.completion_tokens,
                )
                _schedule_post_task_analysis(
                    task.id, task.conversation_id, [agent_id], question
                )
            except asyncio.CancelledError:
                task.status = "stopped"
                task.stop_reason = "stopped"
                task.finished_at = datetime.now(timezone.utc)
                await session.commit()
                await event_broker.emit(
                    "agent_status_changed",
                    conversation_id=task.conversation_id,
                    task_id=task.id,
                    agent_id=agent_id,
                    payload={"status": "stopped", "detail": "已停止"},
                )
                await event_broker.emit(
                    "task_stopped",
                    conversation_id=task.conversation_id,
                    task_id=task.id,
                    agent_id=agent_id,
                    payload={"stop_reason": "stopped"},
                )
                raise
            except ModelError as exc:
                task.status = "failed"
                task.stop_reason = exc.kind
                task.error = str(exc)
                task.finished_at = datetime.now(timezone.utc)
                await session.commit()
                await event_broker.emit(
                    "agent_status_changed",
                    conversation_id=task.conversation_id,
                    task_id=task.id,
                    agent_id=agent_id,
                    payload={"status": "failed", "detail": str(exc)},
                )
                await event_broker.emit(
                    "task_failed",
                    conversation_id=task.conversation_id,
                    task_id=task.id,
                    agent_id=agent_id,
                    payload={
                        "stop_reason": exc.kind,
                        "error": str(exc),
                        "model_diagnostics": exc.to_diagnostic(),
                    },
                )
                logger.warning("任务失败：task=%s error=%s", task.id, exc)
            except Exception as exc:  # noqa: BLE001
                task.status = "failed"
                task.stop_reason = "error"
                task.error = f"{type(exc).__name__}: {exc}"
                task.finished_at = datetime.now(timezone.utc)
                await session.commit()
                await event_broker.emit(
                    "agent_status_changed",
                    conversation_id=task.conversation_id,
                    task_id=task.id,
                    agent_id=agent_id,
                    payload={"status": "failed", "detail": f"{type(exc).__name__}: {exc}"},
                )
                await event_broker.emit(
                    "task_failed",
                    conversation_id=task.conversation_id,
                    task_id=task.id,
                    agent_id=agent_id,
                    payload={
                        "stop_reason": "error",
                        "error": f"{type(exc).__name__}: {exc}",
                    },
                )
                logger.exception("任务异常：task=%s", task.id)

    if multi is not None:
        (
            conversation_id,
            participants,
            question,
            resume,
            ctx_block,
            ctx_pages,
            plan_payload,
            teaching_ctx_payload,
        ) = multi
        await _run_multi_task(
            task_id,
            conversation_id,
            participants,
            question,
            resume=resume,
            classroom_context_block=ctx_block,
            classroom_available_pages=ctx_pages,
            teaching_plan=plan_payload,
            teaching_context=teaching_ctx_payload,
        )


async def _run_multi_task(
    task_id: str,
    conversation_id: str,
    participants: list[str],
    question: str,
    *,
    resume: bool = False,
    classroom_context_block: str | None = None,
    classroom_available_pages: set[int] | None = None,
    teaching_plan: dict | None = None,
    teaching_context: dict | None = None,
) -> None:
    """多 Agent 讨论：真实 Message Bus + LangGraph 动态调度。"""
    try:
        result = await asyncio.wait_for(
            DiscussionRunner(
                conversation_id=conversation_id,
                task_id=task_id,
                question=question,
                participants=participants,
                classroom_context_block=classroom_context_block,
                classroom_available_pages=classroom_available_pages,
                teaching_plan=teaching_plan,
                teaching_context=teaching_context,
            ).run(resume=resume),
            timeout=settings.task_max_seconds + 20,
        )
        async with SessionLocal() as session:
            task = await session.get(TaskExecution, task_id)
            if task is None:
                return
            task.status = "completed"
            task.stop_reason = result.stop_reason
            task.turn_count = result.turns
            task.message_count = result.sent_messages
            task.model_calls = result.model_calls
            task.prompt_tokens = result.prompt_tokens
            task.completion_tokens = result.completion_tokens
            task.finished_at = datetime.now(timezone.utc)
            await session.commit()
        for agent_id in participants:
            await event_broker.emit(
                "agent_status_changed",
                conversation_id=conversation_id,
                task_id=task_id,
                agent_id=agent_id,
                payload={"status": "completed", "detail": "已结束本轮"},
            )
            await event_broker.emit(
                "agent_completed",
                conversation_id=conversation_id,
                task_id=task_id,
                agent_id=agent_id,
                payload={"status": "completed"},
            )
        await event_broker.emit(
            "task_completed",
            conversation_id=conversation_id,
            task_id=task_id,
            payload={
                "stop_reason": result.stop_reason,
                "turns": result.turns,
                "messages": result.sent_messages,
                "model_calls": result.model_calls,
                "prompt_tokens": result.prompt_tokens,
                "completion_tokens": result.completion_tokens,
                "participants": participants,
            },
        )
        logger.info(
            "多 Agent 任务完成：task=%s agents=%s turns=%s messages=%s calls=%s tokens=%s+%s stop=%s",
            task_id,
            participants,
            result.turns,
            result.sent_messages,
            result.model_calls,
            result.prompt_tokens,
            result.completion_tokens,
            result.stop_reason,
        )
        _schedule_post_task_analysis(task_id, conversation_id, participants, question)
    except asyncio.CancelledError:
        await _mark_task(task_id, "stopped", "stopped")
        raise
    except ModelError as exc:
        await _mark_task(task_id, "failed", exc.kind, str(exc), diagnostics=exc.to_diagnostic())
    except TimeoutError:
        await _mark_task(task_id, "failed", "timeout", "多 Agent 讨论超时")
    except Exception as exc:  # noqa: BLE001
        logger.exception("多 Agent 任务异常：task=%s", task_id)
        await _mark_task(task_id, "failed", "error", f"{type(exc).__name__}: {exc}")


def _schedule_post_task_analysis(
    task_id: str, conversation_id: str, participants: list[str], question: str
) -> None:
    """后台提取长期记忆与候选经验，不阻塞任务完成，也不计入任务 Token 预算。"""

    async def _analyze() -> None:
        try:
            await memory_manager.extract_after_task(
                task_id=task_id,
                conversation_id=conversation_id,
                participants=participants,
                question=question,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("长期记忆提取失败：task=%s error=%s", task_id, exc)
        try:
            await experience_manager.extract_after_task(
                task_id=task_id,
                conversation_id=conversation_id,
                participants=participants,
                question=question,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("经验提取失败：task=%s error=%s", task_id, exc)
        try:
            async with SessionLocal() as session:
                conversation = await session.get(Conversation, conversation_id)
                if (
                    conversation is not None
                    and conversation.created_by
                    and conversation.course_id
                ):
                    user = await session.get(User, conversation.created_by)
                    if user is not None and user.role == STUDENT:
                        result = await student_memory_manager.sync_from_evidence(
                            session,
                            school_id=user.school_id,
                            student_id=user.id,
                            course_id=conversation.course_id,
                        )
                        logger.info(
                            "学生个体记忆同步：task=%s created=%s",
                            task_id,
                            result.get("created"),
                        )
        except Exception as exc:  # noqa: BLE001
            logger.warning("学生个体记忆同步失败：task=%s error=%s", task_id, exc)

    asyncio.create_task(_analyze())


async def _mark_task(
    task_id: str, status: str, stop_reason: str, error: str | None = None,
    *, diagnostics: dict | None = None,
) -> None:
    async with SessionLocal() as session:
        task = await session.get(TaskExecution, task_id)
        if task is None:
            return
        task.status = status
        task.stop_reason = stop_reason
        task.error = error
        task.finished_at = datetime.now(timezone.utc)
        conversation_id = task.conversation_id
        participants = list(task.participating_agent_ids)
        await session.commit()
    detail = error or ("已停止" if status == "stopped" else "任务失败")
    for agent_id in participants:
        await event_broker.emit(
            "agent_status_changed",
            conversation_id=conversation_id,
            task_id=task_id,
            agent_id=agent_id,
            payload={"status": status, "detail": detail},
        )
    await event_broker.emit(
        "task_stopped" if status == "stopped" else "task_failed",
        conversation_id=conversation_id,
        task_id=task_id,
        payload={"stop_reason": stop_reason, "error": error, "model_diagnostics": diagnostics},
    )


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def stream_single_agent(
    conversation: Conversation, content: str, context_user_id: str | None = None
) -> AsyncIterator[str]:
    """单 Agent 流式回答（SSE）。每 token 来自真实模型流。"""
    task, user_message = await create_task_and_message(conversation, content, context_user_id=context_user_id)
    agent_id = task.participating_agent_ids[0]
    profile = registry.get(agent_id)

    yield _sse(
        "meta",
        {
            "task_id": task.id,
            "conversation_id": conversation.id,
            "agent_id": agent_id,
            "user_message_id": user_message.id,
            "tokens_budget": settings.task_token_budget,
        },
    )

    async with SessionLocal() as session:
        task_row = await session.get(TaskExecution, task.id)
        if task_row is not None:
            task_row.status = "running"
            await session.commit()
        result = await session.execute(
            select(Message)
            .where(Message.conversation_id == conversation.id)
            .order_by(Message.created_at.asc())
        )
        history = [m for m in result.scalars().all() if m.id != user_message.id]

    await event_broker.emit(
        "agent_started",
        conversation_id=conversation.id,
        task_id=task.id,
        agent_id=agent_id,
        payload={"mode": "single", "question": content[:200]},
    )

    buffer: list[str] = []
    usage = {"prompt_tokens": 0, "completion_tokens": 0}
    meta: dict = {}
    error: str | None = None
    try:
        async for chunk in executor.stream(
            profile,
            content,
            history,
            task_id=task.id,
            conversation_id=conversation.id,
        ):
            if chunk.type == "text":
                buffer.append(chunk.text)
                yield _sse("token", {"text": chunk.text, "agent_id": agent_id})
            elif chunk.type == "done":
                if chunk.usage:
                    usage = {
                        "prompt_tokens": chunk.usage.prompt_tokens,
                        "completion_tokens": chunk.usage.completion_tokens,
                    }
                meta = chunk.meta or {}
            elif chunk.type == "error":
                error = chunk.error or "模型流式调用失败"
        answer = "".join(buffer).strip()
        if error is None and not answer:
            error = "模型返回空内容"
    except Exception as exc:  # noqa: BLE001
        error = f"{type(exc).__name__}: {exc}"

    async with SessionLocal() as session:
        task_row = await session.get(TaskExecution, task.id)
        if task_row is None:
            yield _sse("error", {"message": "任务不存在"})
            return
        if error:
            task_row.status = "failed"
            task_row.error = error
            task_row.stop_reason = "error"
            task_row.finished_at = datetime.now(timezone.utc)
            await session.commit()
            await event_broker.emit(
                "agent_failed",
                conversation_id=conversation.id,
                task_id=task.id,
                agent_id=agent_id,
                payload={"error": error},
            )
            yield _sse("error", {"message": error, "task_id": task.id})
            return

        message = Message(
            conversation_id=conversation.id,
            task_id=task.id,
            sender_type="agent",
            sender_agent_id=agent_id,
            message_type="response",
            content=answer,
            meta={
                "model": profile.runtime.model,
                "usage": usage,
                "streamed": True,
                "tool_calls": meta.get("tool_log") or [],
                "tool_rounds": meta.get("tool_rounds", 0),
            },
        )
        session.add(message)
        task_row.status = "completed"
        task_row.stop_reason = "finish"
        task_row.turn_count = 1
        task_row.message_count = 1
        task_row.model_calls += int(meta.get("model_calls", 1) or 1)
        task_row.prompt_tokens += usage["prompt_tokens"]
        task_row.completion_tokens += usage["completion_tokens"]
        task_row.finished_at = datetime.now(timezone.utc)
        await session.commit()
        await session.refresh(message)

        await event_broker.emit(
            "agent_completed",
            conversation_id=conversation.id,
            task_id=task.id,
            agent_id=agent_id,
            payload={
                "message_id": message.id,
                "tool_calls": len(meta.get("tool_log") or []),
                "tool_rounds": meta.get("tool_rounds", 0),
            },
        )

        yield _sse(
            "done",
            {
                "task_id": task.id,
                "message_id": message.id,
                "agent_id": agent_id,
                "content": answer,
                "usage": usage,
                "model_calls": meta.get("model_calls", 1),
                "tool_rounds": meta.get("tool_rounds", 0),
                "tool_calls": meta.get("tool_log") or [],
                "estimated_prompt_tokens": estimate_tokens(content),
            },
        )
