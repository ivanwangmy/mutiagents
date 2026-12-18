"""Benchmark 专用夹具端点。

本路由只在 Benchmark 模式开启且数据库 Guard 通过时可用；所有数据写入独立
测试库，合成用户身份统一为 ``bench-*@*.invalid``。
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import get_session
from app.models import (
    Agent,
    ClassroomEvent,
    ClassroomParticipant,
    ClassroomSession,
    Conversation,
    ConversationParticipant,
    Course,
    Message,
    Presentation,
    School,
    Slide,
    StoredFile,
    TaskEvent,
    TaskExecution,
    ToolCall,
    User,
)
from app.security.benchmark_guard import assert_benchmark_marker, validate_benchmark_database_url
from app.security.benchmark_session import issue_benchmark_session
from app.security.timeutil import utcnow
from app.services import task_service
from app.services.classroom_context import ClassroomContext, render_context_block

router = APIRouter(prefix="/eval", tags=["benchmark-eval"])


class SlideFixtureIn(BaseModel):
    index: int = Field(ge=1)
    title: str | None = None
    text: str = Field(min_length=1)
    notes: str | None = None


class ClassroomFixtureIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    slides: list[SlideFixtureIn] = Field(min_length=1)
    agents: list[str] = Field(min_length=1, max_length=3)
    initial_slide_index: int = Field(ge=1)
    navigation_mode: Literal["synchronized", "independent"] = "synchronized"
    student_email: str = "bench-student@example.invalid"
    teacher_email: str = "bench-teacher@example.invalid"

    @model_validator(mode="after")
    def _validate_fixture(self) -> "ClassroomFixtureIn":
        indices = [slide.index for slide in self.slides]
        if sorted(indices) != list(range(1, len(indices) + 1)):
            raise ValueError("slides.index 必须从 1 开始连续且不重复")
        if self.initial_slide_index not in indices:
            raise ValueError("initial_slide_index 必须指向已提供的 slide")
        if len(set(self.agents)) != len(self.agents):
            raise ValueError("agents 不能重复")
        for email in (self.student_email, self.teacher_email):
            if not (email.startswith("bench-") and email.endswith(".invalid")):
                raise ValueError("夹具邮箱必须是 bench-*@*.invalid 合成身份")
        return self


class ClassroomFixtureOut(BaseModel):
    marker: str
    isolated: bool
    session_id: str
    conversation_id: str
    presentation_id: str
    course_id: str
    slide_count: int
    initial_slide_index: int
    navigation_mode: str
    teacher_token: str
    student_token: str


def _utcnow_naive() -> datetime:
    value = utcnow()
    return value.replace(tzinfo=None) if value.tzinfo else value


@router.post("/classroom-fixture", response_model=ClassroomFixtureOut, status_code=status.HTTP_201_CREATED)
async def create_classroom_fixture(
    payload: ClassroomFixtureIn, db: AsyncSession = Depends(get_session)
) -> ClassroomFixtureOut:
    validate_benchmark_database_url()
    await assert_benchmark_marker(db)
    marker = settings.benchmark_env_marker

    school = (
        await db.execute(select(School).where(School.code == marker))
    ).scalars().first()
    if school is None:
        raise HTTPException(status_code=409, detail="Benchmark 环境标记不存在")

    teacher = (
        await db.execute(
            select(User).where(User.email == payload.teacher_email, User.school_id == school.id)
        )
    ).scalars().first()
    student = (
        await db.execute(
            select(User).where(User.email == payload.student_email, User.school_id == school.id)
        )
    ).scalars().first()
    if teacher is None or student is None:
        raise HTTPException(status_code=409, detail="Benchmark 合成用户不存在")

    registered = set(
        (await db.execute(select(Agent.id))).scalars().all()
    )
    unknown = [agent_id for agent_id in payload.agents if agent_id not in registered]
    if unknown:
        raise HTTPException(status_code=422, detail=f"未注册 Agent：{unknown}")

    token_hex = secrets.token_hex(4)
    course = Course(
        school_id=school.id,
        teacher_id=teacher.id,
        name=f"[BENCH] {payload.title}",
        code=f"BENCH-{token_hex}",
        term="BENCH",
        class_name="BENCH-FIXTURE",
        status="active",
        description="Benchmark isolated fixture",
    )
    db.add(course)
    await db.flush()

    blob = "\n".join(
        f"第 {slide.index} 页 {slide.title or ''}\n{slide.text}" for slide in payload.slides
    ).encode("utf-8")
    stored_file = StoredFile(
        school_id=school.id,
        course_id=course.id,
        owner_id=teacher.id,
        purpose="presentation",
        original_name=f"{payload.title}.txt",
        storage_backend="local",
        storage_key=f"bench/text-fixture/{uuid.uuid4().hex}.txt",
        mime="text/plain",
        size_bytes=len(blob),
        sha256=hashlib.sha256(blob).hexdigest(),
        status="uploaded",
    )
    db.add(stored_file)
    await db.flush()

    presentation = Presentation(
        school_id=school.id,
        course_id=course.id,
        file_id=stored_file.id,
        title=payload.title,
        version=1,
        slide_count=len(payload.slides),
        status="ready",
        render_status="ready",
        parse_warnings=[],
        uploaded_by=teacher.id,
    )
    db.add(presentation)
    await db.flush()

    for slide in payload.slides:
        db.add(
            Slide(
                presentation_id=presentation.id,
                slide_index=slide.index,
                title=slide.title or f"第 {slide.index} 页",
                text_content=slide.text,
                notes=slide.notes,
                blocks=[{"type": "text", "content": slide.text}],
                image_status="ready",
                parse_warnings=[],
            )
        )

    conversation = Conversation(
        title=f"[BENCH] {payload.title}",
        selected_agent_ids=list(payload.agents),
        status="active",
        created_by=teacher.id,
        course_id=course.id,
        purpose="chat",
        visibility="classroom",
    )
    db.add(conversation)
    await db.flush()

    classroom_session = ClassroomSession(
        school_id=school.id,
        course_id=course.id,
        teacher_id=teacher.id,
        presentation_id=presentation.id,
        title=f"[BENCH] {payload.title}",
        invite_code=f"BENCH{token_hex.upper()}",
        status="active",
        navigation_mode=payload.navigation_mode,
        current_slide_index=payload.initial_slide_index,
        started_at=_utcnow_naive(),
        conversation_id=conversation.id,
    )
    db.add(classroom_session)
    await db.flush()

    conversation.classroom_session_id = classroom_session.id
    db.add(
        ClassroomParticipant(
            classroom_session_id=classroom_session.id,
            user_id=student.id,
            role="student",
            current_slide_index=(
                payload.initial_slide_index if payload.navigation_mode == "independent" else None
            ),
        )
    )
    for agent_id in payload.agents:
        db.add(ConversationParticipant(conversation_id=conversation.id, agent_id=agent_id))

    teacher_token, _ = await issue_benchmark_session(db, email=payload.teacher_email, marker=marker)
    student_token, _ = await issue_benchmark_session(db, email=payload.student_email, marker=marker)
    await db.commit()

    return ClassroomFixtureOut(
        marker=marker,
        isolated=True,
        session_id=classroom_session.id,
        conversation_id=conversation.id,
        presentation_id=presentation.id,
        course_id=course.id,
        slide_count=len(payload.slides),
        initial_slide_index=payload.initial_slide_index,
        navigation_mode=payload.navigation_mode,
        teacher_token=teacher_token,
        student_token=student_token,
    )


class AgentRunIn(BaseModel):
    session_id: str
    agent_ids: list[str] = Field(min_length=1, max_length=3)
    question: str = Field(min_length=1)
    slide_index: int = Field(ge=1)
    slide_snapshot: dict[str, Any]
    page_context_version: str = Field(min_length=1)
    history_slide_indices: list[int] = Field(default_factory=list)
    conversation_history: list[dict[str, Any]] = Field(default_factory=list)
    context: str | None = None
    page_switch_event: bool = True
    wait: bool = False

    @model_validator(mode="after")
    def _validate_run(self) -> "AgentRunIn":
        if len(set(self.agent_ids)) != len(self.agent_ids):
            raise ValueError("agent_ids 不能重复")
        if self.slide_index in self.history_slide_indices:
            raise ValueError("当前页不能同时出现在 history_slide_indices")
        return self


class AgentRunOut(BaseModel):
    task_id: str
    status: str
    page_context_version: str
    injected_pages: list[int]
    rendered_block: str
    conversation_history_injected: int
    page_switch_event_recorded: bool


@router.post("/agent-run", response_model=AgentRunOut, status_code=status.HTTP_202_ACCEPTED)
async def run_agent_with_context(
    payload: AgentRunIn, db: AsyncSession = Depends(get_session)
) -> AgentRunOut:
    """显式注入 PPT/历史页/对话历史后启动任务；不走 /messages/stream。"""
    validate_benchmark_database_url()
    await assert_benchmark_marker(db)
    marker = settings.benchmark_env_marker

    classroom_session = await db.get(ClassroomSession, payload.session_id)
    if classroom_session is None:
        raise HTTPException(status_code=404, detail="Benchmark 课堂会话不存在")
    school = await db.get(School, classroom_session.school_id)
    if school is None or school.code != marker:
        raise HTTPException(status_code=409, detail="课堂会话不属于 Benchmark 环境")

    conversation = await db.get(Conversation, classroom_session.conversation_id)
    if conversation is None:
        raise HTTPException(status_code=409, detail="课堂会话缺少对话")

    registered = set((await db.execute(select(Agent.id))).scalars().all())
    unknown = [agent_id for agent_id in payload.agent_ids if agent_id not in registered]
    if unknown:
        raise HTTPException(status_code=422, detail=f"未注册 Agent：{unknown}")
    conversation.selected_agent_ids = list(payload.agent_ids)
    await db.flush()

    base_time = _utcnow_naive()
    for index, item in enumerate(payload.conversation_history):
        sender_type = str(item.get("sender_type") or "user")
        sender_agent_id = item.get("sender_agent_id")
        receiver_agent_id = item.get("receiver_agent_id")
        if sender_agent_id is not None and sender_agent_id not in registered:
            raise HTTPException(status_code=422, detail=f"未注册 sender_agent_id：{sender_agent_id}")
        if receiver_agent_id is not None and receiver_agent_id not in registered:
            raise HTTPException(status_code=422, detail=f"未注册 receiver_agent_id：{receiver_agent_id}")
        db.add(
            Message(
                conversation_id=conversation.id,
                sender_type=sender_type,
                sender_agent_id=sender_agent_id,
                receiver_agent_id=receiver_agent_id,
                message_type=str(item.get("message_type") or "message"),
                content=str(item.get("content") or ""),
                meta=dict(item.get("metadata") or {}),
                created_at=base_time - timedelta(seconds=len(payload.conversation_history) - index),
            )
        )

    snapshot = payload.slide_snapshot
    current_slide = {
        "slide_index": payload.slide_index,
        "title": snapshot.get("title"),
        "text": snapshot.get("text") or snapshot.get("text_content") or "",
        "elements": snapshot.get("elements") or [],
        "notes": snapshot.get("notes"),
        "parse_limited": bool(snapshot.get("parse_limited", False)),
    }

    history_slides: list[Slide] = []
    if payload.history_slide_indices:
        history_slides = list(
            (
                await db.execute(
                    select(Slide).where(
                        Slide.presentation_id == classroom_session.presentation_id,
                        Slide.slide_index.in_(payload.history_slide_indices),
                    )
                )
            ).scalars().all()
        )
    retrieval: list[dict[str, Any]] = [
        {
            "label": f"[p{slide.slide_index}]",
            "slide_index": slide.slide_index,
            "title": slide.title or f"第 {slide.slide_index} 页",
            "excerpt": (slide.text_content or "")[:200],
        }
        for slide in sorted(history_slides, key=lambda item: item.slide_index)
    ]
    if payload.context:
        retrieval.append(
            {
                "label": f"[p{payload.slide_index}]",
                "slide_index": payload.slide_index,
                "title": "显式上下文",
                "excerpt": payload.context[:200],
            }
        )

    presentation = await db.get(Presentation, classroom_session.presentation_id)
    available_pages = sorted(
        {payload.slide_index, *[slide.slide_index for slide in history_slides]}
    )
    ctx = ClassroomContext(
        session_id=classroom_session.id,
        course_id=classroom_session.course_id,
        presentation_id=classroom_session.presentation_id,
        current_slide_index=payload.slide_index,
        current_slide=current_slide,
        retrieval=retrieval,
        available_pages=available_pages,
        snapshot_at=utcnow().isoformat(),
        navigation_mode=classroom_session.navigation_mode,
        context_scope="explicit",
        viewer_user_id=None,
        presentation_title=presentation.title if presentation else "",
        presentation_version=presentation.version if presentation else 1,
        total_slides=presentation.slide_count if presentation else 0,
        page_context_version=payload.page_context_version,
    )
    ctx_dict = ctx.to_dict()

    event_recorded = False
    if payload.page_switch_event:
        db.add(
            ClassroomEvent(
                classroom_session_id=classroom_session.id,
                event_type="slide_change",
                payload={
                    "slide_index": payload.slide_index,
                    "changed_by": "benchmark-explicit-injection",
                    "navigation_mode": classroom_session.navigation_mode,
                    "page_context_version": payload.page_context_version,
                },
            )
        )
        event_recorded = True

    student = (
        await db.execute(
            select(User).where(
                User.email == "bench-student@example.invalid",
                User.school_id == classroom_session.school_id,
            )
        )
    ).scalars().first()
    task, _ = await task_service.create_task_and_message(
        conversation,
        payload.question,
        context_user_id=student.id if student else None,
        db=db,
    )
    await db.commit()

    if payload.wait:
        await task_service.run_task(task.id, explicit_classroom_context=ctx_dict)
    else:
        task_service.start_task(task.id, explicit_classroom_context=ctx_dict)

    return AgentRunOut(
        task_id=task.id,
        status="accepted",
        page_context_version=ctx.page_context_version,
        injected_pages=available_pages,
        rendered_block=render_context_block(ctx),
        conversation_history_injected=len(payload.conversation_history),
        page_switch_event_recorded=event_recorded,
    )


class ContextReadbackOut(BaseModel):
    task_id: str
    status: str
    context: dict[str, Any]
    rendered_block: str
    page_context_version: str
    available_pages: list[int]
    context_scope: str


class ExecutionReadbackOut(BaseModel):
    task_id: str
    status: str
    output: str
    messages: list[dict[str, Any]]
    agent_messages: list[dict[str, Any]]
    tool_calls: list[dict[str, Any]]
    task_events: list[dict[str, Any]]
    model_calls: int
    token_usage: dict[str, int]
    latency_ms: int | None
    error_diagnostics: dict[str, Any]
    prompt_version: str | None
    model_version: str | None


async def _benchmark_task(db: AsyncSession, task_id: str) -> TaskExecution:
    validate_benchmark_database_url()
    await assert_benchmark_marker(db)
    task = await db.get(TaskExecution, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    return task


def _message_dict(message: Message) -> dict[str, Any]:
    return {
        "id": message.id,
        "task_id": message.task_id,
        "sender_type": message.sender_type,
        "sender_agent_id": message.sender_agent_id,
        "receiver_agent_id": message.receiver_agent_id,
        "message_type": message.message_type,
        "content": message.content,
        "metadata": message.meta,
        "created_at": message.created_at.isoformat() if message.created_at else None,
    }


@router.get(
    "/tasks/{task_id}/classroom-context", response_model=ContextReadbackOut
)
async def read_classroom_context(
    task_id: str, db: AsyncSession = Depends(get_session)
) -> ContextReadbackOut:
    task = await _benchmark_task(db, task_id)
    if not task.classroom_context:
        raise HTTPException(status_code=409, detail="任务没有可回读的课堂上下文")
    ctx = ClassroomContext.from_dict(task.classroom_context)
    return ContextReadbackOut(
        task_id=task.id,
        status=task.status,
        context=ctx.to_dict(),
        rendered_block=render_context_block(ctx),
        page_context_version=ctx.page_context_version,
        available_pages=ctx.available_pages,
        context_scope=ctx.context_scope,
    )


@router.get("/tasks/{task_id}/execution", response_model=ExecutionReadbackOut)
async def read_execution(
    task_id: str, db: AsyncSession = Depends(get_session)
) -> ExecutionReadbackOut:
    task = await _benchmark_task(db, task_id)
    messages = list(
        (
            await db.execute(
                select(Message)
                .where(or_(Message.task_id == task.id, Message.id == task.user_message_id))
                .order_by(Message.created_at.asc())
            )
        ).scalars().all()
    )
    agent_messages = [
        _message_dict(message) for message in messages if message.sender_type == "agent"
    ]
    tool_rows = list(
        (
            await db.execute(
                select(ToolCall)
                .where(ToolCall.task_id == task.id)
                .order_by(ToolCall.created_at.asc())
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
    latency_ms: int | None = None
    if task.started_at and task.finished_at:
        try:
            latency_ms = int((task.finished_at - task.started_at).total_seconds() * 1000)
        except TypeError:
            latency_ms = None

    plan = task.teaching_plan or {}
    return ExecutionReadbackOut(
        task_id=task.id,
        status=task.status,
        output="\n".join(str(item.get("content") or "") for item in agent_messages),
        messages=[_message_dict(message) for message in messages],
        agent_messages=agent_messages,
        tool_calls=[
            {
                "id": row.id,
                "agent_id": row.agent_id,
                "tool_name": row.tool_name,
                "status": row.status,
                "duration_ms": row.duration_ms,
                "error": row.error,
            }
            for row in tool_rows
        ],
        task_events=[
            {
                "event_type": row.event_type,
                "agent_id": row.agent_id,
                "payload": row.payload,
            }
            for row in event_rows
        ],
        model_calls=int(task.model_calls or 0),
        token_usage={
            "prompt_tokens": int(task.prompt_tokens or 0),
            "completion_tokens": int(task.completion_tokens or 0),
        },
        latency_ms=latency_ms,
        error_diagnostics={"error": task.error} if task.error else {},
        prompt_version=str(plan.get("prompt_version")) if plan.get("prompt_version") else None,
        model_version=str(plan.get("model_version") or settings.model_name),
    )
