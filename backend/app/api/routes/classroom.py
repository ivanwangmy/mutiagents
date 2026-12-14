from __future__ import annotations

import asyncio
import json
import queue as std_queue
import time

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthenticatedSession, get_current_session, get_session
from app.db.session import SessionLocal
from app.events.classroom_bus import classroom_bus, events_since
from app.models import ClassroomEvent
from app.schemas.classroom import (
    ClassroomAgentsUpdate,
    ClassroomJoinIn,
    ClassroomSessionCreate,
    ClassroomSessionOut,
    NavigationModeIn,
    ReadingPageIn,
    SlideChangeIn,
)
from app.services import classroom_service

router = APIRouter(tags=["classroom"])


def _sse(event_id: int, event_type: str, payload: dict) -> str:
    data = json.dumps(payload, ensure_ascii=False, default=str)
    return f"id: {event_id}\nevent: {event_type}\ndata: {data}\n\n"


@router.post(
    "/courses/{course_id}/classroom-sessions",
    response_model=ClassroomSessionOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_classroom_session(
    course_id: str,
    payload: ClassroomSessionCreate,
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> ClassroomSessionOut:
    return await classroom_service.create_session(
        db,
        ctx.user,
        course_id,
        payload.presentation_id,
        payload.title,
        payload.agent_ids,
        payload.navigation_mode,
    )


@router.get(
    "/courses/{course_id}/classroom-sessions",
    response_model=list[ClassroomSessionOut],
)
async def list_classroom_sessions(
    course_id: str,
    include_ended: bool = False,
    include_archived: bool = False,
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> list[ClassroomSessionOut]:
    return await classroom_service.list_sessions(
        db,
        course_id,
        ctx.user,
        include_ended=include_ended,
        include_archived=include_archived,
    )


@router.post(
    "/classroom-sessions/join",
    response_model=ClassroomSessionOut,
)
async def join_classroom_session(
    payload: ClassroomJoinIn,
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> ClassroomSessionOut:
    return await classroom_service.join_session(
        db, ctx.user, payload.invite_code, payload.session_id
    )


@router.get(
    "/classroom-sessions/{session_id}",
    response_model=ClassroomSessionOut,
)
async def get_classroom_session(
    session_id: str,
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> ClassroomSessionOut:
    session = await classroom_service.get_session(db, session_id)
    return await classroom_service.get_session_detail(db, session, ctx.user)


@router.post(
    "/classroom-sessions/{session_id}/slide",
    response_model=ClassroomSessionOut,
)
async def change_slide(
    session_id: str,
    payload: SlideChangeIn,
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> ClassroomSessionOut:
    session = await classroom_service.get_session(db, session_id)
    return await classroom_service.change_slide(
        db, session, ctx.user, payload.slide_index
    )


@router.post(
    "/classroom-sessions/{session_id}/reading-page",
    response_model=ClassroomSessionOut,
)
async def change_reading_page(
    session_id: str,
    payload: ReadingPageIn,
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> ClassroomSessionOut:
    """学生保存自己的阅读页（仅自由翻页模式，只能改自己）。"""
    session = await classroom_service.get_session(db, session_id)
    return await classroom_service.change_reading_page(
        db, session, ctx.user, payload.slide_index
    )


@router.patch(
    "/classroom-sessions/{session_id}/navigation-mode",
    response_model=ClassroomSessionOut,
)
async def change_navigation_mode(
    session_id: str,
    payload: NavigationModeIn,
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> ClassroomSessionOut:
    """教师切换 PPT 翻页方式；学生无权操作。"""
    session = await classroom_service.get_session(db, session_id)
    return await classroom_service.change_navigation_mode(
        db, session, ctx.user, payload.mode
    )


@router.post(
    "/classroom-sessions/{session_id}/agents",
    response_model=ClassroomSessionOut,
)
async def update_classroom_agents(
    session_id: str,
    payload: ClassroomAgentsUpdate,
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> ClassroomSessionOut:
    session = await classroom_service.get_session(db, session_id)
    updated = await classroom_service.update_session_agents(
        db, session, ctx.user, payload.agent_ids
    )
    await classroom_bus.emit(
        db,
        session.id,
        "agent_combo_changed",
        {"agent_ids": updated.agent_ids, "changed_by": ctx.user.id},
    )
    return updated


@router.post(
    "/classroom-sessions/{session_id}/leave",
    response_model=ClassroomSessionOut,
)
async def leave_classroom_session(
    session_id: str,
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> ClassroomSessionOut:
    session = await classroom_service.get_session(db, session_id)
    return await classroom_service.leave_session(db, session, ctx.user)


@router.post(
    "/classroom-sessions/{session_id}/end",
    response_model=ClassroomSessionOut,
)
async def end_classroom_session(
    session_id: str,
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> ClassroomSessionOut:
    session = await classroom_service.get_session(db, session_id)
    return await classroom_service.end_session(db, session, ctx.user)


@router.post(
    "/classroom-sessions/{session_id}/archive",
    response_model=ClassroomSessionOut,
)
async def archive_classroom_session(
    session_id: str,
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> ClassroomSessionOut:
    session = await classroom_service.get_session(db, session_id)
    return await classroom_service.archive_session(db, session, ctx.user)


@router.delete(
    "/classroom-sessions/{session_id}",
    response_model=ClassroomSessionOut,
)
async def delete_classroom_session(
    session_id: str,
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> ClassroomSessionOut:
    session = await classroom_service.get_session(db, session_id)
    return await classroom_service.delete_session(db, session, ctx.user)


@router.get("/classroom-sessions/{session_id}/events")
async def classroom_session_events(
    session_id: str,
    request: Request,
    last_event_id: int = 0,
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> StreamingResponse:
    """课堂 SSE：slide_change / participant_joined / participant_left / session_ended。

    先按 Last-Event-ID 补拉缺失事件，再推送实时事件；15s 心跳探测断线。
    """
    session = await classroom_service.get_session(db, session_id)
    is_participant = await classroom_service._is_participant(db, session.id, ctx.user.id)
    # 结束后参与者 left_at 已置位，允许教师/课程成员按只读事件回放历史。
    can_replay = await classroom_service.assert_can_replay(db, session, ctx.user)
    if not is_participant and not can_replay:
        raise HTTPException(status_code=403, detail="未加入该课堂")

    after = max(last_event_id or 0, 0)
    header_value = request.headers.get("last-event-id")
    if header_value and header_value.strip().lstrip("-").isdigit():
        after = max(after, int(header_value.strip()))

    async def generator():
        last = after
        async with SessionLocal() as replay_db:
            rows: list[ClassroomEvent] = await events_since(
                replay_db, session.id, last
            )
        for row in rows:
            last = row.id
            yield _sse(row.id, row.event_type, row.payload or {})

        queue = classroom_bus.subscribe(session.id)
        last_heartbeat = time.monotonic()
        try:
            while True:
                try:
                    msg = queue.get_nowait()
                except std_queue.Empty:
                    if await request.is_disconnected():
                        return
                    await asyncio.sleep(0.2)
                    if time.monotonic() - last_heartbeat >= 15:
                        yield ": keep-alive\n\n"
                        last_heartbeat = time.monotonic()
                    continue
                if int(msg["id"]) <= last:
                    continue
                last = int(msg["id"])
                last_heartbeat = time.monotonic()
                yield _sse(
                    int(msg["id"]),
                    str(msg["type"]),
                    msg.get("payload") or {},
                )
        finally:
            classroom_bus.unsubscribe(session.id, queue)

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
