"""证据提取异步任务（第三轮）。

复用现有 asyncio.create_task（不引入 Celery）。提供：
- 异步执行、任务重试（可配置次数）、幂等（靠证据唯一键）；
- 失败记录（task 状态 + 错误）、任务状态查询；
- 批量处理历史消息（分批、可限量）。

任务状态保存在进程内字典（进程重启后丢失已完成态，但证据已落库，幂等保证不重复）；
如需跨进程持久任务，属后续基础设施决策，不在本轮引入。
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Coroutine

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.logging import get_logger

logger = get_logger(__name__)

TASK_PENDING = "pending"
TASK_RUNNING = "running"
TASK_SUCCESS = "success"
TASK_FAILED = "failed"
TASK_SKIPPED = "skipped"


@dataclass(slots=True)
class ExtractionTask:
    task_id: str
    owner_id: str | None = None
    status: str = TASK_PENDING
    attempts: int = 0
    error: str | None = None
    result: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "status": self.status,
            "attempts": self.attempts,
            "error": self.error,
            "result": self.result,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class ExtractionTaskRunner:
    """进程内异步任务运行器。work 为可注入的异步工作函数，便于测试。"""

    def __init__(self, session_maker: async_sessionmaker[AsyncSession]) -> None:
        self._maker = session_maker
        self._tasks: dict[str, ExtractionTask] = {}
        self._handles: dict[str, asyncio.Task] = {}

    def submit(
        self,
        work: Callable[[AsyncSession], Coroutine[Any, Any, dict[str, Any]]],
        *,
        max_retries: int = 2,
        owner_id: str | None = None,
    ) -> str:
        task_id = str(uuid.uuid4())
        self._tasks[task_id] = ExtractionTask(task_id=task_id, owner_id=owner_id)
        handle = asyncio.create_task(self._run(task_id, work, max_retries))
        self._handles[task_id] = handle
        handle.add_done_callback(lambda _h: self._handles.pop(task_id, None))
        return task_id

    async def _run(
        self,
        task_id: str,
        work: Callable[[AsyncSession], Coroutine[Any, Any, dict[str, Any]]],
        max_retries: int,
    ) -> None:
        task = self._tasks[task_id]
        task.status = TASK_RUNNING
        task.updated_at = datetime.now(timezone.utc).isoformat()
        last_error: str | None = None
        for attempt in range(max_retries + 1):
            task.attempts = attempt + 1
            try:
                async with self._maker() as session:
                    outcome = await work(session)
                task.result = outcome or {}
                task.status = task.result.get("status", TASK_SUCCESS)
                task.error = None
                task.updated_at = datetime.now(timezone.utc).isoformat()
                logger.info("证据提取任务完成 task=%s status=%s attempts=%s", task_id, task.status, task.attempts)
                return
            except Exception as exc:  # 任务级失败重试
                last_error = f"{type(exc).__name__}: {exc}"
                logger.warning("证据提取任务失败 task=%s attempt=%s: %s", task_id, attempt + 1, last_error)
                if attempt < max_retries:
                    await asyncio.sleep(0.05 * (attempt + 1))
        task.status = TASK_FAILED
        task.error = last_error
        task.updated_at = datetime.now(timezone.utc).isoformat()

    def get(self, task_id: str) -> dict[str, Any] | None:
        task = self._tasks.get(task_id)
        return task.to_dict() if task else None

    def owner_of(self, task_id: str) -> str | None:
        task = self._tasks.get(task_id)
        return task.owner_id if task else None

    def list(self) -> list[dict[str, Any]]:
        return [t.to_dict() for t in self._tasks.values()]

    def cancel(self, task_id: str) -> bool:
        handle = self._handles.get(task_id)
        if handle and not handle.done():
            handle.cancel()
            return True
        return False
