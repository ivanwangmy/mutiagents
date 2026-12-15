from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.registry import registry
from app.api.deps import get_current_session, get_optional_session
from app.core.config import settings
from app.db.session import SessionLocal, get_session
from app.events import TERMINAL_EVENT_TYPES, TERMINAL_TASK_STATUSES, event_broker
from app.memory.experience import experience_manager
from app.models import (
    ClassroomParticipant,
    Conversation,
    Course,
    CourseMember,
    Message,
    TaskEvent,
    TaskExecution,
    UserFeedback,
)
from app.security.roles import STUDENT, TEACHER
from app.security.sessions import AuthenticatedSession, resolve_session
from app.schemas.conversation import (
    ConversationCreate,
    ConversationSummary,
    ConversationUpdate,
    MessageOut,
    SendMessageRequest,
    SendMessageResponse,
)
from app.services import classroom_service, conversation_service, task_service
from app.services import learning_service

router = APIRouter(prefix="/conversations", tags=["conversations"])

# 仅内部审计使用、不向前端推送的事件类型（可能含内部决策原因，避免暴露思维链）
HIDDEN_EVENT_TYPES = frozenset(
    {
        "agent.decision",
        "message.published",
        "task.finished",
        "teaching_plan_ready",
        "agent_skipped",
        "quality_check_completed",
        "synthesis_failed",
    }
)


class FeedbackCreate(BaseModel):
    message_id: str | None = None
    agent_id: str | None = None
    rating: int = Field(ge=-1, le=1)
    comment: str = Field(default="", max_length=800)


async def _summary(session: AsyncSession, conversation: Conversation) -> ConversationSummary:
    last = await session.execute(
        select(Message.content)
        .where(Message.conversation_id == conversation.id)
        .order_by(Message.created_at.desc())
        .limit(1)
    )
    preview = last.scalar_one_or_none()
    return ConversationSummary(
        id=conversation.id,
        title=conversation.title,
        selected_agent_ids=conversation.selected_agent_ids,
        status=conversation.status,
        course_id=conversation.course_id,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        last_message=(preview[:80] if preview else None),
        topic=conversation.topic,
        purpose=conversation.purpose,
        classroom_session_id=conversation.classroom_session_id,
    )


def _task_event_sse(row: TaskEvent) -> str:
    data = {
        "event_id": row.id,
        "event_type": row.event_type,
        "conversation_id": row.conversation_id,
        "task_id": row.task_id,
        "agent_id": row.agent_id,
        "timestamp": row.created_at.isoformat(),
        "payload": row.payload or {},
    }
    body = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"id: {row.id}\nevent: {row.event_type}\ndata: {body}\n\n"


async def _validate_course_access(
    session: AsyncSession,
    course_id: str,
    optional_session: AuthenticatedSession | None,
) -> Course:
    """课程问答的归属校验：教师须为课程负责人，学生须在课，管理员不参与。"""
    if optional_session is None:
        raise HTTPException(status_code=400, detail="课程问答需要登录后使用")
    user = optional_session.user
    course = await session.get(Course, course_id)
    if course is None or course.deleted_at is not None:
        raise HTTPException(status_code=404, detail="课程不存在")
    if user.role == TEACHER:
        if course.teacher_id != user.id:
            raise HTTPException(status_code=403, detail="只能对自己负责的课程发起课程问答")
        return course
    if user.role == STUDENT:
        member = (
            await session.execute(
                select(CourseMember.id).where(
                    CourseMember.course_id == course.id,
                    CourseMember.user_id == user.id,
                    CourseMember.left_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if member is None:
            raise HTTPException(status_code=403, detail="你不在该课程中，无法发起课程问答")
        return course
    raise HTTPException(status_code=403, detail="管理员不能发起课程问答")


def _guard_design_conversation(
    conversation: Conversation,
    optional_session: AuthenticatedSession | None,
) -> None:
    """课程设计讨论只对创建教师本人可见；其他对话保持原有行为。"""
    if conversation.purpose != "design":
        return
    if optional_session is None or conversation.created_by != optional_session.user.id:
        raise HTTPException(
            status_code=403, detail="课程设计讨论仅创建者本人可访问"
        )


async def _is_active_course_member(
    session: AsyncSession, course_id: str, user_id: str
) -> bool:
    """用户是否为课程在籍成员（未退课）。"""
    row = (
        await session.execute(
            select(CourseMember.id).where(
                CourseMember.course_id == course_id,
                CourseMember.user_id == user_id,
                CourseMember.left_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    return row is not None


async def _is_classroom_participant(
    session: AsyncSession, classroom_session_id: str, user_id: str
) -> bool:
    """用户是否为课堂参与者（含已退出但属于该课堂的历史记录）。"""
    row = (
        await session.execute(
            select(ClassroomParticipant.id).where(
                ClassroomParticipant.classroom_session_id == classroom_session_id,
                ClassroomParticipant.user_id == user_id,
            )
        )
    ).scalar_one_or_none()
    return row is not None


async def _guard_visibility(
    conversation: Conversation,
    optional_session: AuthenticatedSession | None,
    session: AsyncSession,
) -> None:
    """会话可见性服务端鉴权（fail-closed）。

    核心原则：任何会话读取端点都不得仅凭会话 ID 放行；必须服务端校验当前
    登录用户与会话的归属/课程关系。visibility 语义：
      - private：仅创建者本人可访问；教师角色不自动获得访问权。
      - course：课程公共讨论，仅创建者、课程负责教师、在籍课程成员可访问。
      - classroom：课堂讨论，仅创建者、课程负责教师、在籍课程成员、
        该课堂参与者可访问。
      - NULL（历史 purpose=chat 会话）：fail-closed，一律按 private 处理，
        不得沿用旧的“默认开放”行为（防止历史私人讨论被任意持 ID 者读取）。
      - 其它未知取值：fail-closed，一律拒绝。
    未登录用户在所有情况下均被拒绝（401）。
    """
    user = optional_session.user if optional_session else None
    if user is None:
        raise HTTPException(status_code=401, detail="需要登录才能访问该会话")

    user_id = user.id
    visibility = conversation.visibility
    created_by = conversation.created_by

    # NULL 历史会话按 private 处理；private 与未知取值均仅创建者可见。
    effective = visibility if visibility is not None else "private"
    if effective in {"private", "course", "classroom"}:
        if created_by is not None and user_id == created_by:
            return
    # 未知取值落到下方 fail-closed。

    if effective == "course" and conversation.course_id:
        course = await session.get(Course, conversation.course_id)
        if course is not None and course.deleted_at is None:
            if course.teacher_id == user_id or await _is_active_course_member(
                session, course.id, user_id
            ):
                return
        raise HTTPException(status_code=403, detail="无权访问该课程讨论")

    if effective == "classroom" and conversation.course_id:
        course = await session.get(Course, conversation.course_id)
        permitted = False
        if course is not None and course.deleted_at is None:
            permitted = course.teacher_id == user_id or await _is_active_course_member(
                session, course.id, user_id
            )
        if not permitted and conversation.classroom_session_id:
            permitted = await _is_classroom_participant(
                session, conversation.classroom_session_id, user_id
            )
        if permitted:
            return
        raise HTTPException(status_code=403, detail="无权访问该课堂讨论")

    if effective == "private":
        raise HTTPException(status_code=403, detail="该讨论为私人讨论，仅创建者可访问")

    # visibility 为未知取值：fail-closed。
    raise HTTPException(status_code=403, detail="无法确定该会话可见性，已拒绝访问")


def _infer_visibility(conversation: Conversation) -> str:
    """创建时推断可见性：课堂>课程>私人；design 归私人。"""
    if conversation.purpose == "design":
        return "private"
    if conversation.classroom_session_id:
        return "classroom"
    if conversation.course_id:
        return "course"
    return "private"


@router.post("", response_model=ConversationSummary, status_code=201)
async def create_conversation(
    payload: ConversationCreate,
    session: AsyncSession = Depends(get_session),
    optional_session: AuthenticatedSession | None = Depends(get_optional_session),
) -> ConversationSummary:
    if payload.course_id:
        await _validate_course_access(session, payload.course_id, optional_session)
    try:
        conversation = await conversation_service.create_conversation(session, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    # 记录创建者，供各 Agent 按当前用户权限检索课程知识；未登录时保持空。
    if optional_session is not None:
        conversation.created_by = optional_session.user.id
    # 第二轮：写入可见性。课堂会话由 classroom_service 创建时已带 classroom_session_id，
    # 这里对所有新建会话统一推断，确保私人自由讨论默认 private。
    conversation.visibility = _infer_visibility(conversation)
    await session.commit()
    # commit 会使 ORM 对象属性过期；_summary 随后会同步序列化（model_validate），
    # 必须先刷新以避免在非 greenlet 上下文中触发懒加载（MissingGreenlet）。
    await session.refresh(conversation)
    await event_broker.emit(
        "conversation_started",
        conversation_id=conversation.id,
        payload={
            "title": conversation.title,
            "selected_agent_ids": conversation.selected_agent_ids,
        },
    )
    return await _summary(session, conversation)


@router.get("", response_model=list[ConversationSummary])
async def list_conversations(
    mine: bool = False,
    session: AsyncSession = Depends(get_session),
    optional_session: AuthenticatedSession | None = Depends(get_optional_session),
) -> list[ConversationSummary]:
    user_id = optional_session.user.id if optional_session else None
    conversations = await conversation_service.list_conversations(
        session, created_by=user_id if mine else None
    )
    # 列表端点与详情端点使用同一套服务端鉴权：逐条按可见性判定，
    # 不可见会话直接跳过（而非抛错中断整页），NULL 历史会话同样 fail-closed。
    visible: list[Conversation] = []
    for conversation in conversations:
        try:
            _guard_design_conversation(conversation, optional_session)
            await _guard_visibility(conversation, optional_session, session)
        except HTTPException:
            continue
        visible.append(conversation)
    return [await _summary(session, c) for c in visible]


@router.get("/{conversation_id}")
async def get_conversation(
    conversation_id: str,
    session: AsyncSession = Depends(get_session),
    optional_session: AuthenticatedSession | None = Depends(get_optional_session),
) -> dict:
    conversation = await conversation_service.get_conversation(session, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="对话不存在")
    _guard_design_conversation(conversation, optional_session)
    await _guard_visibility(conversation, optional_session, session)
    messages = await conversation_service.list_messages(session, conversation_id)
    active = await session.execute(
        select(TaskExecution.id)
        .where(
            TaskExecution.conversation_id == conversation_id,
            TaskExecution.status.in_(("pending", "running")),
        )
        .order_by(TaskExecution.started_at.desc())
        .limit(1)
    )
    return {
        "conversation": (await _summary(session, conversation)).model_dump(mode="json"),
        "messages": [
            conversation_service.to_message_out(message).model_dump(mode="json")
            for message in messages
        ],
        "active_task_id": active.scalar_one_or_none(),
        "agents": [
            {
                "id": agent_id,
                "name": registry.get(agent_id).name,
                "role_label": registry.get(agent_id).role_label,
                "avatar": registry.get(agent_id).avatar,
                "theme_color": registry.get(agent_id).theme_color,
            }
            for agent_id in conversation.selected_agent_ids
        ],
    }


@router.get("/{conversation_id}/events")
async def conversation_events(
    conversation_id: str,
    request: Request,
    task_id: str | None = None,
    last_event_id: int | None = None,
    session: AsyncSession = Depends(get_session),
    ctx: AuthenticatedSession = Depends(get_current_session),
) -> StreamingResponse:
    """SSE 实时事件流。

    - 先补拉 `id > Last-Event-ID` 的历史事件，再推送实时事件；
    - 支持 `Last-Event-ID` 请求头（EventSource 自动重连）或 `last_event_id` 查询参数；
    - 指定 `task_id` 时只推送该任务的事件，并在 task_completed/task_failed/task_stopped 后关闭；
    - 每 15 秒发送一次注释心跳，用于探测断线。
    """
    conversation = await conversation_service.get_conversation(session, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="对话不存在")
    _guard_design_conversation(conversation, ctx)
    await _guard_visibility(conversation, ctx, session)

    if task_id is not None:
        task = await session.get(TaskExecution, task_id)
        if task is None or task.conversation_id != conversation_id:
            raise HTTPException(status_code=404, detail="任务不存在")

    after = max(last_event_id or 0, 0)
    header_value = request.headers.get("last-event-id")
    if header_value and header_value.strip().isdigit():
        after = max(after, int(header_value.strip()))

    async def generator():
        last = after
        async with event_broker.subscribe(conversation_id) as queue:
            async with SessionLocal() as db:
                stmt = select(TaskEvent).where(
                    TaskEvent.conversation_id == conversation_id,
                    TaskEvent.id > last,
                )
                if task_id is not None:
                    stmt = stmt.where(TaskEvent.task_id == task_id)
                rows = list(
                    (
                        await db.execute(
                            stmt.order_by(TaskEvent.id.asc()).limit(1000)
                        )
                    )
                    .scalars()
                    .all()
                )
                terminal = False
                if task_id is not None:
                    task_row = await db.get(TaskExecution, task_id)
                    terminal = bool(
                        task_row and task_row.status in TERMINAL_TASK_STATUSES
                    )

            for row in rows:
                last = row.id
                if row.event_type in HIDDEN_EVENT_TYPES:
                    continue
                yield _task_event_sse(row)
                if row.event_type in TERMINAL_EVENT_TYPES:
                    terminal = True
            if terminal and (task_id is not None or rows):
                return

            while True:
                try:
                    record = await asyncio.wait_for(queue.get(), timeout=15)
                except asyncio.TimeoutError:
                    if await request.is_disconnected():
                        return
                    # 长连接期间复核会话：会话被撤销/过期后立即关闭
                    raw_token = request.cookies.get(settings.session_cookie_name)
                    async with SessionLocal() as check_db:
                        alive = await resolve_session(
                            check_db, raw_token, renew=False
                        )
                    if alive is None:
                        return
                    yield ": keep-alive\n\n"
                    continue
                if task_id is not None and record.task_id != task_id:
                    continue
                if record.event_id <= last:
                    continue
                last = record.event_id
                if record.event_type in HIDDEN_EVENT_TYPES:
                    continue
                yield record.to_sse()
                if record.event_type in TERMINAL_EVENT_TYPES:
                    return

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.patch("/{conversation_id}", response_model=ConversationSummary)
async def update_conversation(
    conversation_id: str,
    payload: ConversationUpdate,
    session: AsyncSession = Depends(get_session),
    optional_session: AuthenticatedSession | None = Depends(get_optional_session),
) -> ConversationSummary:
    existing = await conversation_service.get_conversation(session, conversation_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="对话不存在")
    _guard_design_conversation(existing, optional_session)
    await _guard_visibility(existing, optional_session, session)
    try:
        conversation = await conversation_service.update_conversation(
            session, conversation_id, payload
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if conversation is None:
        raise HTTPException(status_code=404, detail="对话不存在")
    return await _summary(session, conversation)


@router.delete("/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: str,
    session: AsyncSession = Depends(get_session),
    optional_session: AuthenticatedSession | None = Depends(get_optional_session),
) -> None:
    existing = await conversation_service.get_conversation(session, conversation_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="对话不存在")
    _guard_design_conversation(existing, optional_session)
    await _guard_visibility(existing, optional_session, session)
    deleted = await conversation_service.delete_conversation(session, conversation_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="对话不存在")


@router.get("/{conversation_id}/messages", response_model=list[MessageOut])
async def list_messages(
    conversation_id: str,
    limit: int = 200,
    before: str | None = None,
    session: AsyncSession = Depends(get_session),
    optional_session: AuthenticatedSession | None = Depends(get_optional_session),
) -> list[MessageOut]:
    conversation = await conversation_service.get_conversation(session, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="对话不存在")
    _guard_design_conversation(conversation, optional_session)
    await _guard_visibility(conversation, optional_session, session)
    messages = await conversation_service.list_messages(session, conversation_id, limit=limit, before=before)
    return [conversation_service.to_message_out(message) for message in messages]


@router.post("/{conversation_id}/messages", response_model=SendMessageResponse, status_code=202)
async def send_message(
    conversation_id: str,
    payload: SendMessageRequest,
    session: AsyncSession = Depends(get_session),
    optional_session: AuthenticatedSession | None = Depends(get_optional_session),
) -> SendMessageResponse:
    conversation = await conversation_service.get_conversation(session, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="对话不存在")
    _guard_design_conversation(conversation, optional_session)
    await _guard_visibility(conversation, optional_session, session)
    await classroom_service.assert_can_post(
        session, conversation, optional_session.user if optional_session else None
    )
    try:
        task, user_message = await task_service.create_task_and_message(
            conversation,
            payload.content.strip(),
            context_user_id=optional_session.user.id if optional_session else None,
        )
    except (ValueError, task_service.TaskConflictError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    task_service.start_task(task.id)
    if optional_session is not None and conversation.course_id:
        event = await learning_service.record_question_event(
            session,
            conversation=conversation,
            student=optional_session.user,
            message=user_message,
            content=payload.content.strip(),
        )
        if event is not None:
            await session.commit()
    return SendMessageResponse(
        task_id=task.id,
        user_message=conversation_service.to_message_out(user_message),
        status=task.status,
    )


@router.post("/{conversation_id}/feedback", status_code=201)
async def submit_feedback(
    conversation_id: str,
    payload: FeedbackCreate,
    session: AsyncSession = Depends(get_session),
    optional_session: AuthenticatedSession | None = Depends(get_optional_session),
) -> dict:
    """用户明确反馈：写入 UserFeedback 并立即走经验候选提取与验证。"""
    conversation = await conversation_service.get_conversation(session, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="对话不存在")
    _guard_design_conversation(conversation, optional_session)
    await _guard_visibility(conversation, optional_session, session)

    agent_id = payload.agent_id
    if payload.message_id:
        message = await session.get(Message, payload.message_id)
        if message is None or message.conversation_id != conversation_id:
            raise HTTPException(status_code=404, detail="消息不存在")
        agent_id = agent_id or message.sender_agent_id
    if agent_id is None:
        raise HTTPException(status_code=400, detail="反馈必须关联到一个 Agent")
    if agent_id not in conversation.selected_agent_ids:
        raise HTTPException(status_code=400, detail="该 Agent 不在当前对话参与者中")

    feedback = UserFeedback(
        conversation_id=conversation_id,
        message_id=payload.message_id,
        agent_id=agent_id,
        rating=payload.rating,
        comment=payload.comment.strip(),
    )
    session.add(feedback)
    await session.commit()
    await session.refresh(feedback)

    learning_event = None
    if optional_session is not None and conversation.course_id:
        learning_event = await learning_service.record_feedback_event(
            session,
            conversation=conversation,
            student=optional_session.user,
            feedback=feedback,
        )
        if learning_event is not None:
            await session.commit()

    experience = await experience_manager.create_from_feedback(feedback)
    return {
        "id": feedback.id,
        "conversation_id": feedback.conversation_id,
        "message_id": feedback.message_id,
        "agent_id": feedback.agent_id,
        "rating": feedback.rating,
        "comment": feedback.comment,
        "created_at": feedback.created_at.isoformat(),
        "learning_event_id": learning_event.id if learning_event else None,
        "experience": experience,
    }


@router.post("/{conversation_id}/messages/stream")
async def send_message_stream(
    conversation_id: str,
    payload: SendMessageRequest,
    session: AsyncSession = Depends(get_session),
    optional_session: AuthenticatedSession | None = Depends(get_optional_session),
) -> StreamingResponse:
    conversation = await conversation_service.get_conversation(session, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="对话不存在")
    _guard_design_conversation(conversation, optional_session)
    await _guard_visibility(conversation, optional_session, session)
    await classroom_service.assert_can_post(
        session, conversation, optional_session.user if optional_session else None
    )
    if len(registry.validate_participants(conversation.selected_agent_ids)) != 1:
        raise HTTPException(status_code=400, detail="当前阶段仅支持单 Agent 流式对话")
    return StreamingResponse(
        task_service.stream_single_agent(
            conversation,
            payload.content.strip(),
            context_user_id=optional_session.user.id if optional_session else None,
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
