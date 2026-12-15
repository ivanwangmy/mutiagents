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
from app.security.roles import PLATFORM_ADMIN, TEACHER
from app.security.sessions import AuthenticatedSession
from app.services import learning_evidence_service as evidence_svc

router = APIRouter(prefix="/learning-extraction", tags=["learning-extraction"])

# 进程内任务运行器（单实例）
_runner: ExtractionTaskRunner | None = None


def _get_runner() -> ExtractionTaskRunner:
    global _runner
    if _runner is None:
        _runner = ExtractionTaskRunner(SessionLocal)
    return _runner


async def _require_course_teacher(
    db: AsyncSession, *, actor: AuthenticatedSession, course_id: str, student_id: str
) -> None:
    """触发提取/重算前必须核验：教师为课程负责人，且目标学生为在课成员。

    修复 P0：此前仅校验 TEACHER 角色，任意教师可对他课学生触发写入。
    """
    if not await evidence_svc.access_allowed(
        db, actor=actor.user, student_id=student_id, course_id=course_id
    ):
        raise HTTPException(status_code=403, detail="仅课程负责人可对本课程在课学生触发学情提取/重算")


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
    db: AsyncSession = Depends(get_session),
) -> dict:
    """教师/系统触发对一条真实消息的证据提取（异步）。"""
    await _require_course_teacher(
        db, actor=ctx, course_id=payload.course_id, student_id=payload.student_id
    )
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

    task_id = runner.submit(work, owner_id=ctx.user.id)
    return {"task_id": task_id, "status": "pending"}


@router.get("/tasks/{task_id}")
async def get_task(
    task_id: str,
    ctx: AuthenticatedSession = Depends(require_roles(TEACHER)),
) -> dict:
    runner = _get_runner()
    result = runner.get(task_id)
    if result is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    owner = runner.owner_of(task_id)
    if ctx.user.role != PLATFORM_ADMIN and owner != ctx.user.id:
        raise HTTPException(status_code=403, detail="无权查看他人触发的提取任务")
    return result


@router.post("/states/refresh")
async def refresh_states(
    payload: RefreshStatesRequest,
    ctx: AuthenticatedSession = Depends(require_roles(TEACHER)),
    db: AsyncSession = Depends(get_session),
) -> dict:
    """按证据重算学生某课程的知识状态（规则化，模型不直接写掌握度）。"""
    await _require_course_teacher(
        db, actor=ctx, course_id=payload.course_id, student_id=payload.student_id
    )
    result = await refresh_states_for_student_course(
        db, student_id=payload.student_id, course_id=payload.course_id
    )
    # 证据/状态更新后生成可追溯快照（幂等，无证据则跳过）。
    from app.services.learning_data_service import (
        refresh_course_snapshot,
        refresh_student_snapshot,
    )

    await refresh_student_snapshot(db, student_id=payload.student_id, course_id=payload.course_id)
    await refresh_course_snapshot(db, course_id=payload.course_id)
    await db.commit()
    return result
