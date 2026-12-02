from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_admin
from app.core.logging import get_logger
from app.db.session import get_session
from app.models import Course, SystemBootstrapState, User
from app.schemas.auth import RoleUpdateRequest, UserOut
from app.security.roles import PLATFORM_ADMIN
from app.security.sessions import AuthenticatedSession
from app.security.timeutil import utcnow

logger = get_logger(__name__)
router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/overview", response_model=dict)
async def overview(
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> dict:
    rows = (
        await db.execute(
            select(User.role, func.count())
            .where(User.deleted_at.is_(None))
            .group_by(User.role)
        )
    ).all()
    counts = {role: int(total) for role, total in rows}
    course_count = int(
        (
            await db.execute(
                select(func.count())
                .select_from(Course)
                .where(Course.deleted_at.is_(None))
            )
        ).scalar_one()
    )
    state = await db.get(SystemBootstrapState, 1)
    return {
        "users": counts,
        "courses": course_count,
        "admin_initialized": bool(state.admin_initialized) if state else False,
    }


@router.get("/users", response_model=list[UserOut])
async def list_users(
    q: str | None = Query(default=None, max_length=80),
    role: str | None = Query(default=None, max_length=20),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> list[UserOut]:
    stmt = select(User).where(User.deleted_at.is_(None))
    if role:
        stmt = stmt.where(User.role == role)
    if q:
        keyword = f"%{q.strip()}%"
        stmt = stmt.where(or_(User.email.ilike(keyword), User.name.ilike(keyword)))
    stmt = stmt.order_by(User.created_at.desc()).limit(limit).offset(offset)
    rows = (await db.execute(stmt)).scalars().all()
    return [UserOut.model_validate(row) for row in rows]


@router.post("/users/{user_id}/role", response_model=UserOut)
async def update_user_role(
    user_id: str,
    payload: RoleUpdateRequest,
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> UserOut:
    target = await db.get(User, user_id)
    if target is None or target.deleted_at is not None:
        raise HTTPException(status_code=404, detail="用户不存在")
    if target.id == ctx.user.id:
        raise HTTPException(status_code=400, detail="不能修改自己的角色")
    if target.role == PLATFORM_ADMIN:
        raise HTTPException(status_code=400, detail="不能通过该接口修改管理员角色")
    if target.school_id != ctx.user.school_id:
        raise HTTPException(status_code=403, detail="只能管理本校用户")

    previous = target.role
    target.role = payload.role
    db.add(target)
    await db.commit()
    # 审计日志：不记录密码、Token 等敏感信息
    logger.info(
        "角色变更 operator=%s target=%s %s->%s reason=%s at=%s",
        ctx.user.email,
        target.email,
        previous,
        target.role,
        payload.reason or "-",
        utcnow().isoformat(),
    )
    return UserOut.model_validate(target)
