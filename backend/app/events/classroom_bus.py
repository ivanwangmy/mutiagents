"""课堂实时事件总线：持久化 + 进程内扇出，支持 Last-Event-ID 重放。

使用线程安全的 ``queue.Queue`` 而非 ``asyncio.Queue``，使扇出在不同事件循环
（如多个 TestClient 实例）之间也能正常工作；SSE 生成器以短间隔轮询消费。
仅保证单 FastAPI 进程内的实时性；多 worker 场景不在本轮范围。
"""
from __future__ import annotations

import queue as std_queue
from collections import defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ClassroomEvent


class ClassroomBus:
    def __init__(self) -> None:
        self._subscribers: dict[str, set[std_queue.Queue[dict[str, Any]]]] = defaultdict(set)

    async def emit(
        self,
        db: AsyncSession,
        session_id: str,
        event_type: str,
        payload: dict[str, Any],
    ) -> int:
        row = ClassroomEvent(
            classroom_session_id=session_id,
            event_type=event_type,
            payload=payload,
        )
        db.add(row)
        await db.flush()
        event_id = int(row.id)
        await db.commit()
        await db.refresh(row)

        message: dict[str, Any] = {
            "id": event_id,
            "type": event_type,
            "payload": payload,
        }
        for queue in list(self._subscribers.get(session_id, set())):
            try:
                queue.put_nowait(message)
            except std_queue.Full:
                # 慢消费者丢弃实时推送；其重连时会从 DB 补拉，不丢事件。
                continue
        return event_id

    def subscribe(self, session_id: str) -> std_queue.Queue[dict[str, Any]]:
        queue: std_queue.Queue[dict[str, Any]] = std_queue.Queue(maxsize=2000)
        self._subscribers[session_id].add(queue)
        return queue

    def unsubscribe(
        self, session_id: str, queue: std_queue.Queue[dict[str, Any]]
    ) -> None:
        subs = self._subscribers.get(session_id)
        if not subs:
            return
        subs.discard(queue)
        if not subs:
            self._subscribers.pop(session_id, None)


classroom_bus = ClassroomBus()


async def events_since(
    db: AsyncSession, session_id: str, last_id: int
) -> list[ClassroomEvent]:
    stmt = (
        select(ClassroomEvent)
        .where(ClassroomEvent.classroom_session_id == session_id)
        .where(ClassroomEvent.id > last_id)
        .order_by(ClassroomEvent.id)
    )
    return list((await db.execute(stmt)).scalars().all())
