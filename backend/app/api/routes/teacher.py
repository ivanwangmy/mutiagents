"""教师工作空间接口（第 10 轮）。

- ``/teacher/workspace``：教师首页聚合（课程、最近课堂、最近课件、待办、学情摘要）；
- ``/teacher/design-discussions``：1–3 个 Agent 的课程设计讨论空间。

所有接口都要求教师身份，并强制课程归属校验；学生与管理员不可访问。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.registry import registry
from app.api.deps import require_roles
from app.db.session import get_session
from app.models import Conversation, ConversationParticipant, Course, Message
from app.security.roles import TEACHER
from app.security.sessions import AuthenticatedSession
from app.security.timeutil import as_utc, utcnow
from app.services.teacher_workspace import build_teacher_workspace

router = APIRouter(prefix="/teacher", tags=["teacher"])


class DesignDiscussionCreate(BaseModel):
    course_id: str
    title: str = Field(default="", max_length=120)
    agent_ids: list[str] = Field(min_length=1, max_length=3)


async def _owned_course(db: AsyncSession, course_id: str, teacher_id: str) -> Course:
    course = await db.get(Course, course_id)
    if course is None or course.deleted_at is not None:
        raise HTTPException(status_code=404, detail="课程不存在")
    if course.teacher_id != teacher_id:
        raise HTTPException(status_code=403, detail="只能管理自己负责的课程")
    return course


async def _load_design_conversation(
    db: AsyncSession, conversation_id: str, teacher_id: str
) -> Conversation:
    conversation = await db.get(Conversation, conversation_id)
    if (
        conversation is None
        or conversation.purpose != "design"
        or conversation.created_by != teacher_id
    ):
        raise HTTPException(status_code=404, detail="课程设计讨论不存在")
    return conversation


async def _design_summary(db: AsyncSession, conversation: Conversation) -> dict:
    last = (
        await db.execute(
            select(Message.content)
            .where(Message.conversation_id == conversation.id)
            .order_by(Message.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    course = (
        await db.get(Course, conversation.course_id)
        if conversation.course_id
        else None
    )
    agents = []
    for agent_id in conversation.selected_agent_ids:
        try:
            profile = registry.get(agent_id)
        except KeyError:
            agents.append(
                {"id": agent_id, "name": agent_id, "role_label": "", "avatar": None}
            )
            continue
        agents.append(
            {
                "id": profile.id,
                "name": profile.name,
                "role_label": profile.role_label,
                "avatar": profile.avatar,
            }
        )
    return {
        "id": conversation.id,
        "title": conversation.title,
        "course_id": conversation.course_id,
        "course_name": course.name if course else None,
        "selected_agent_ids": conversation.selected_agent_ids,
        "agents": agents,
        "status": conversation.status,
        "last_message": (last[:80] if last else None),
        "created_at": (
            as_utc(conversation.created_at) or utcnow()
        ).isoformat(),
        "updated_at": (
            as_utc(conversation.updated_at) or as_utc(conversation.created_at) or utcnow()
        ).isoformat(),
    }


@router.get("/workspace")
async def teacher_workspace(
    days: int = Query(default=30, ge=1, le=365),
    ctx: AuthenticatedSession = Depends(require_roles(TEACHER)),
    db: AsyncSession = Depends(get_session),
) -> dict:
    return await build_teacher_workspace(db, ctx.user, days=days)


@router.get("/design-discussions")
async def list_design_discussions(
    course_id: str | None = Query(default=None),
    ctx: AuthenticatedSession = Depends(require_roles(TEACHER)),
    db: AsyncSession = Depends(get_session),
) -> dict:
    if course_id:
        await _owned_course(db, course_id, ctx.user.id)
    stmt = select(Conversation).where(
        Conversation.purpose == "design",
        Conversation.created_by == ctx.user.id,
    )
    if course_id:
        stmt = stmt.where(Conversation.course_id == course_id)
    rows = list(
        (
            await db.execute(stmt.order_by(Conversation.updated_at.desc()))
        )
        .scalars()
        .all()
    )
    return {
        "count": len(rows),
        "discussions": [await _design_summary(db, row) for row in rows],
    }


@router.post(
    "/design-discussions",
    status_code=status.HTTP_201_CREATED,
)
async def create_design_discussion(
    payload: DesignDiscussionCreate,
    ctx: AuthenticatedSession = Depends(require_roles(TEACHER)),
    db: AsyncSession = Depends(get_session),
) -> dict:
    course = await _owned_course(db, payload.course_id, ctx.user.id)
    try:
        agent_ids = registry.validate_participants(payload.agent_ids)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not 1 <= len(agent_ids) <= 3:
        raise HTTPException(status_code=400, detail="参与者数量必须在 1 到 3 之间")

    conversation = Conversation(
        title=(payload.title or "").strip() or f"{course.name} · 课程设计讨论",
        selected_agent_ids=agent_ids,
        course_id=course.id,
        created_by=ctx.user.id,
        purpose="design",
        visibility="private",  # 第二轮：课程设计讨论仅创建者可见。
    )
    db.add(conversation)
    await db.flush()
    for agent_id in agent_ids:
        db.add(
            ConversationParticipant(
                conversation_id=conversation.id, agent_id=agent_id
            )
        )
    await db.commit()
    await db.refresh(conversation)
    return await _design_summary(db, conversation)


@router.get("/design-discussions/{conversation_id}")
async def get_design_discussion(
    conversation_id: str,
    ctx: AuthenticatedSession = Depends(require_roles(TEACHER)),
    db: AsyncSession = Depends(get_session),
) -> dict:
    conversation = await _load_design_conversation(db, conversation_id, ctx.user.id)
    return await _design_summary(db, conversation)


@router.delete("/design-discussions/{conversation_id}")
async def delete_design_discussion(
    conversation_id: str,
    ctx: AuthenticatedSession = Depends(require_roles(TEACHER)),
    db: AsyncSession = Depends(get_session),
) -> dict:
    conversation = await _load_design_conversation(db, conversation_id, ctx.user.id)
    await db.delete(conversation)
    await db.commit()
    return {"id": conversation_id, "deleted": True}
