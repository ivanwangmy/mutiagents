"""证据提取与状态更新 API（第三轮）。

触发提取、查询任务状态、重算状态。全部用后端从真实事件提供的 ID，
前端/模型不得编造 student_id/course_id/message_id。
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.core.config import settings
from app.db.session import SessionLocal, get_session
from app.learning_extraction.service import ExtractionInput, extract_and_store
from app.learning_extraction.state_updater import refresh_states_for_student_course
from app.learning_extraction.task_runner import ExtractionTaskRunner
from app.model.registry import model_registry
from app.security.roles import TEACHER
from app.security.sessions import AuthenticatedSession

router = APIRouter(prefix="/learning-extraction", tags=["learning-extraction"])

# 进程内任务运行器（单实例）
_runner: ExtractionTaskRunner | None = None


def _get_runner() -> ExtractionTaskRunner:
    global _runner
    if _runner is None:
        _runner = ExtractionTaskRunner(SessionLocal)
    return _runner


class ExtractRequest(BaseModel):
    message_id: str
    student_id: str
    course_id: str
    sender_kind: str = "user"
    content: str
    history_hint: str | None = None


class RefreshStatesRequest(BaseModel):
    student_id: str
    course_id: str


@router.post("/extract", status_code=202)
async def trigger_extraction(
    payload: ExtractRequest,
    ctx: AuthenticatedSession = Depends(require_roles(TEACHER)),
) -> dict:
    """教师/系统触发对一条真实消息的证据提取（异步）。"""
    runner = _get_runner()

    async def work(session: AsyncSession) -> dict:
        provider = model_registry.get(model="deepseek-flash", temperature=0.1, max_tokens=800)
        outcome = await extract_and_store(
            session,
            input=ExtractionInput(
                message_id=payload.message_id,
                student_id=payload.student_id,
                course_id=payload.course_id,
                sender_kind=payload.sender_kind,
                content=payload.content,
                history_hint=payload.history_hint,
            ),
            provider=provider,
        )
        await session.commit()
        return {"status": outcome.status, "evidence_id": outcome.evidence_id, "reason": outcome.reason}

    task_id = runner.submit(work)
    return {"task_id": task_id, "status": "pending"}


@router.get("/tasks/{task_id}")
async def get_task(
    task_id: str,
    ctx: AuthenticatedSession = Depends(require_roles(TEACHER)),
) -> dict:
    result = _get_runner().get(task_id)
    if result is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    return result


@router.post("/states/refresh")
async def refresh_states(
    payload: RefreshStatesRequest,
    ctx: AuthenticatedSession = Depends(require_roles(TEACHER)),
    db: AsyncSession = Depends(get_session),
) -> dict:
    """按证据重算学生某课程的知识状态（规则化，模型不直接写掌握度）。"""
    result = await refresh_states_for_student_course(
        db, student_id=payload.student_id, course_id=payload.course_id
    )
    await db.commit()
    return result
