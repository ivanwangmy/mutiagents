from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_session
from app.db.session import get_session
from app.models import College, Major, School, User
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    LoginResponse,
    RegisterRequest,
    UserOut,
    UserUpdateRequest,
)
from app.security.csrf import verify_request_origin
from app.security.passwords import hash_password, password_problem, verify_password
from app.security.rate_limit import login_limiter
from app.security.sessions import (
    AuthenticatedSession,
    clear_session_cookie,
    create_session,
    revoke_all_sessions,
    revoke_session,
    set_session_cookie,
)
from app.services.identity import create_user, email_problem, normalize_email

router = APIRouter(prefix="/auth", tags=["auth"])


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


async def _user_payload(db: AsyncSession, user: User) -> UserOut:
    """用户输出附带学校/学院/专业名称，供个人中心与知识中心展示归属。"""
    payload = UserOut.model_validate(user)
    school = await db.get(School, user.school_id)
    major = await db.get(Major, user.major_id) if user.major_id else None
    college = (
        await db.get(College, major.college_id) if major and major.college_id else None
    )
    payload.school_name = school.name if school else None
    payload.college_name = college.name if college else None
    payload.major_name = major.name if major else None
    return payload


@router.post(
    "/register",
    response_model=LoginResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(verify_request_origin)],
)
async def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_session),
) -> LoginResponse:
    email = normalize_email(payload.email)
    problem = email_problem(email)
    if problem:
        raise HTTPException(status_code=400, detail=problem)
    if not payload.name.strip():
        raise HTTPException(status_code=400, detail="姓名不能为空")
    pwd_problem = password_problem(payload.password)
    if pwd_problem:
        raise HTTPException(status_code=400, detail=pwd_problem)

    existing = (
        await db.execute(select(User).where(User.email == email))
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=409, detail="该邮箱已被注册")

    try:
        user = await create_user(
            db,
            email=email,
            password=payload.password,
            name=payload.name,
            student_no=payload.student_no,
            major_id=payload.major_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="该邮箱已被注册") from exc

    raw_token = await create_session(db, user, request)
    await db.commit()
    set_session_cookie(response, raw_token)
    return LoginResponse(user=await _user_payload(db, user))


@router.post(
    "/login",
    response_model=LoginResponse,
    dependencies=[Depends(verify_request_origin)],
)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_session),
) -> LoginResponse:
    email = normalize_email(payload.email)
    limiter_key = f"{email}|{_client_ip(request)}"
    if login_limiter.is_locked(limiter_key):
        raise HTTPException(status_code=429, detail="登录失败次数过多，请稍后再试")

    user = (
        await db.execute(select(User).where(User.email == email))
    ).scalar_one_or_none()
    if (
        user is None
        or user.status != "active"
        or user.deleted_at is not None
        or not verify_password(payload.password, user.password_hash)
    ):
        login_limiter.record_failure(limiter_key)
        raise HTTPException(status_code=401, detail="邮箱或密码错误")

    login_limiter.reset(limiter_key)
    raw_token = await create_session(db, user, request)
    await db.commit()
    set_session_cookie(response, raw_token)
    return LoginResponse(
        user=await _user_payload(db, user),
        must_change_password=user.must_change_password,
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> Response:
    await revoke_session(db, ctx.token_hash, "logout")
    await db.commit()
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session_cookie(response)
    return response


@router.get("/me", response_model=UserOut)
async def me(
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> UserOut:
    return await _user_payload(db, ctx.user)


@router.patch("/me", response_model=UserOut)
async def update_me(
    payload: UserUpdateRequest,
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> UserOut:
    user = ctx.user
    if payload.name is not None:
        if not payload.name.strip():
            raise HTTPException(status_code=400, detail="姓名不能为空")
        user.name = payload.name.strip()
    if payload.student_no is not None:
        user.student_no = payload.student_no.strip() or None
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return await _user_payload(db, user)


@router.post("/change-password", response_model=dict)
async def change_password(
    payload: ChangePasswordRequest,
    response: Response,
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> dict:
    user = ctx.user
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="当前密码不正确")
    if payload.new_password == payload.current_password:
        raise HTTPException(status_code=400, detail="新密码不能与当前密码相同")
    pwd_problem = password_problem(payload.new_password)
    if pwd_problem:
        raise HTTPException(status_code=400, detail=pwd_problem)

    user.password_hash = hash_password(payload.new_password)
    user.must_change_password = False
    db.add(user)
    # 改密后撤销该用户全部会话（含当前会话），强制重新登录
    await revoke_all_sessions(db, user.id, "password_changed")
    await db.commit()
    clear_session_cookie(response)
    return {"relogin_required": True, "message": "密码已修改，请重新登录"}
