from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_session, get_current_user, require_teacher
from app.db.session import get_session
from app.models import (
    ClassroomSession,
    College,
    Course,
    CourseInvitation,
    CourseMember,
    CurriculumCourse,
    CurriculumVersion,
    Major,
    School,
    User,
)
from app.schemas.course import (
    CourseCreateRequest,
    CourseOut,
    CourseUpdateRequest,
    CurriculumCatalogCourseOut,
    CurriculumCatalogOut,
    CurriculumCatalogVersionOut,
    CurriculumOptionOut,
    InvitationCreateRequest,
    InvitationOut,
    JoinCourseRequest,
    JoinCourseResponse,
    MemberOut,
)
from app.security.rate_limit import join_limiter
from app.security.roles import PLATFORM_ADMIN, STUDENT, TEACHER
from app.security.sessions import AuthenticatedSession
from app.security.timeutil import utcnow
from app.services import course_service
from app.services.course_service import InvitationInvalidError

router = APIRouter(prefix="/courses", tags=["courses"])
curriculum_router = APIRouter(prefix="/curriculum", tags=["curriculum"])


async def _load_course(db: AsyncSession, course_id: str) -> Course:
    course = await db.get(Course, course_id)
    if course is None or course.deleted_at is not None:
        raise HTTPException(status_code=404, detail="课程不存在")
    return course


def _ensure_owner(course: Course, user: User) -> None:
    if course.teacher_id != user.id:
        raise HTTPException(status_code=403, detail="只能管理自己负责的课程")


async def _active_membership(
    db: AsyncSession, course_id: str, user_id: str
) -> CourseMember | None:
    row = (
        await db.execute(
            select(CourseMember).where(
                CourseMember.course_id == course_id,
                CourseMember.user_id == user_id,
                CourseMember.left_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    return row


@curriculum_router.get("/options", response_model=list[CurriculumOptionOut])
async def curriculum_options(
    ctx: AuthenticatedSession = Depends(require_teacher),
    db: AsyncSession = Depends(get_session),
) -> list[CurriculumOptionOut]:
    rows = (
        await db.execute(
            select(CurriculumCourse, CurriculumVersion, Major)
            .join(
                CurriculumVersion,
                CurriculumCourse.curriculum_version_id == CurriculumVersion.id,
            )
            .join(Major, CurriculumVersion.major_id == Major.id)
            .where(
                CurriculumVersion.school_id == ctx.user.school_id,
                CurriculumVersion.deleted_at.is_(None),
                # 只有已发布版本可用于建课，未审核方案不得进入教学
                CurriculumVersion.status == "published",
            )
            .order_by(CurriculumCourse.suggested_term, CurriculumCourse.name)
            .limit(300)
        )
    ).all()
    return [
        CurriculumOptionOut(
            id=course.id,
            name=course.name,
            category=course.category,
            credits=float(course.credits) if course.credits is not None else None,
            suggested_term=course.suggested_term,
            version_code=version.version_code,
            major_name=major.name,
        )
        for course, version, major in rows
    ]


@curriculum_router.get("/catalog", response_model=CurriculumCatalogOut)
async def curriculum_catalog(
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> CurriculumCatalogOut:
    """当前用户所在学校/专业已发布培养方案的只读目录（学生与教师均可查看）。"""
    user = ctx.user
    school = await db.get(School, user.school_id)
    major = await db.get(Major, user.major_id) if user.major_id else None
    college = await db.get(College, major.college_id) if major and major.college_id else None

    versions: list[CurriculumCatalogVersionOut] = []
    if major is not None:
        rows = list(
            (
                await db.execute(
                    select(CurriculumVersion)
                    .where(
                        CurriculumVersion.major_id == major.id,
                        CurriculumVersion.status == "published",
                        CurriculumVersion.deleted_at.is_(None),
                    )
                    .order_by(CurriculumVersion.published_at.desc())
                    .limit(3)
                )
            )
            .scalars()
            .all()
        )
        for version in rows:
            courses = list(
                (
                    await db.execute(
                        select(CurriculumCourse)
                        .where(CurriculumCourse.curriculum_version_id == version.id)
                        .order_by(CurriculumCourse.suggested_term, CurriculumCourse.name)
                        .limit(300)
                    )
                )
                .scalars()
                .all()
            )
            versions.append(
                CurriculumCatalogVersionOut(
                    id=version.id,
                    version_code=version.version_code,
                    title=version.title,
                    status=version.status,
                    total_credits=(
                        float(version.total_credits)
                        if version.total_credits is not None
                        else None
                    ),
                    duration_years=version.duration_years,
                    degree=version.degree,
                    published_at=version.published_at,
                    courses=[
                        CurriculumCatalogCourseOut(
                            id=course.id,
                            course_code=course.course_code,
                            name=course.name,
                            category=course.category,
                            credits=(
                                float(course.credits) if course.credits is not None else None
                            ),
                            total_hours=course.total_hours,
                            suggested_term=course.suggested_term,
                        )
                        for course in courses
                    ],
                )
            )

    return CurriculumCatalogOut(
        school_id=user.school_id,
        school_name=school.name if school else "",
        college_name=college.name if college else None,
        major_id=major.id if major else None,
        major_name=major.name if major else None,
        versions=versions,
    )


@router.get("", response_model=list[CourseOut])
async def list_courses(
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> list[CourseOut]:
    user = ctx.user
    if user.role == TEACHER:
        courses = (
            (
                await db.execute(
                    select(Course)
                    .where(Course.teacher_id == user.id, Course.deleted_at.is_(None))
                    .order_by(Course.created_at.desc())
                )
            )
            .scalars()
            .all()
        )
        return await course_service.enrich_courses(db, list(courses))
    if user.role == STUDENT:
        courses = (
            (
                await db.execute(
                    select(Course)
                    .join(CourseMember, CourseMember.course_id == Course.id)
                    .where(
                        CourseMember.user_id == user.id,
                        CourseMember.left_at.is_(None),
                        Course.deleted_at.is_(None),
                    )
                    .order_by(CourseMember.joined_at.desc())
                )
            )
            .scalars()
            .all()
        )
        return await course_service.enrich_courses(
            db, list(courses), viewer_id=user.id
        )
    # 管理员不浏览课程内容
    return []


@router.post("", response_model=CourseOut, status_code=status.HTTP_201_CREATED)
async def create_course(
    payload: CourseCreateRequest,
    ctx: AuthenticatedSession = Depends(require_teacher),
    db: AsyncSession = Depends(get_session),
) -> CourseOut:
    user = ctx.user
    name = payload.name.strip()
    term = payload.term.strip()
    class_name = (payload.class_name or "").strip() or None
    if not name or not term:
        raise HTTPException(status_code=400, detail="课程名称和学期不能为空")

    # curriculum_course_id 可选：传入时绑定到某门培养方案课程，不传则创建独立课程。
    curriculum_course_id = (payload.curriculum_course_id or "").strip() or None
    curriculum_version_id: str | None = None
    resolved_course_id: str | None = None
    school_id = user.school_id
    major_id = user.major_id

    if curriculum_course_id:
        row = (
            await db.execute(
                select(CurriculumCourse, CurriculumVersion)
                .join(
                    CurriculumVersion,
                    CurriculumCourse.curriculum_version_id == CurriculumVersion.id,
                )
                .where(CurriculumCourse.id == curriculum_course_id)
            )
        ).first()
        if row is None:
            raise HTTPException(status_code=400, detail="培养方案课程不存在")
        cc, version = row
        if version.status != "published" or version.deleted_at is not None:
            raise HTTPException(
                status_code=400, detail="该培养方案尚未发布，不能用于建课"
            )
        curriculum_version_id = version.id
        resolved_course_id = cc.id
        school_id = version.school_id
        major_id = version.major_id

    course = Course(
        school_id=school_id,
        major_id=major_id,
        curriculum_version_id=curriculum_version_id,
        curriculum_course_id=resolved_course_id,
        teacher_id=user.id,
        name=name,
        code=payload.code.strip() if payload.code else None,
        term=term,
        class_name=class_name,
        status="active",
        description=payload.description.strip() if payload.description else None,
    )
    db.add(course)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        msg = str(exc.orig) if exc.orig else str(exc)
        raise HTTPException(
            status_code=409,
            detail=f"课程创建冲突：{msg}",
        ) from exc

    enriched = await course_service.enrich_courses(db, [course])
    return enriched[0]


@router.get("/{course_id}", response_model=CourseOut)
async def get_course(
    course_id: str,
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> CourseOut:
    user = ctx.user
    if user.role == PLATFORM_ADMIN:
        raise HTTPException(status_code=403, detail="管理员不能浏览课程内容")
    course = await _load_course(db, course_id)
    if user.role == TEACHER:
        _ensure_owner(course, user)
        enriched = await course_service.enrich_courses(db, [course])
        return enriched[0]

    member = await _active_membership(db, course.id, user.id)
    if member is None:
        raise HTTPException(status_code=404, detail="课程不存在")
    enriched = await course_service.enrich_courses(
        db, [course], viewer_id=user.id
    )
    return enriched[0]


@router.patch("/{course_id}", response_model=CourseOut)
async def update_course(
    course_id: str,
    payload: CourseUpdateRequest,
    ctx: AuthenticatedSession = Depends(require_teacher),
    db: AsyncSession = Depends(get_session),
) -> CourseOut:
    course = await _load_course(db, course_id)
    _ensure_owner(course, ctx.user)

    if payload.name is not None:
        name = payload.name.strip()
        if not name:
            raise HTTPException(status_code=400, detail="课程名称不能为空")
        course.name = name
    if payload.term is not None:
        term = payload.term.strip()
        if not term:
            raise HTTPException(status_code=400, detail="学期不能为空")
        course.term = term
    if payload.class_name is not None:
        course.class_name = payload.class_name.strip() or None
    if payload.description is not None:
        course.description = payload.description.strip() or None
    if payload.status is not None:
        course.status = payload.status

    db.add(course)
    await db.commit()
    enriched = await course_service.enrich_courses(db, [course])
    return enriched[0]


@router.delete("/{course_id}", status_code=status.HTTP_200_OK)
async def archive_course(
    course_id: str,
    ctx: AuthenticatedSession = Depends(require_teacher),
    db: AsyncSession = Depends(get_session),
) -> dict:
    course = await _load_course(db, course_id)
    _ensure_owner(course, ctx.user)
    active_classroom = (
        await db.execute(
            select(func.count())
            .select_from(ClassroomSession)
            .where(
                ClassroomSession.course_id == course.id,
                ClassroomSession.ended_at.is_(None),
            )
        )
    ).scalar_one()
    if int(active_classroom) > 0:
        raise HTTPException(status_code=409, detail="存在进行中的课堂，暂不能归档课程")

    course.status = "archived"
    course.deleted_at = utcnow()
    db.add(course)
    await db.commit()
    return {"id": course.id, "status": course.status}


@router.get("/{course_id}/members", response_model=list[MemberOut])
async def list_members(
    course_id: str,
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> list[MemberOut]:
    user = ctx.user
    if user.role == PLATFORM_ADMIN:
        raise HTTPException(status_code=403, detail="管理员不能浏览课程成员")
    course = await _load_course(db, course_id)
    is_owner = course.teacher_id == user.id
    if not is_owner:
        member = await _active_membership(db, course.id, user.id)
        if member is None:
            raise HTTPException(status_code=404, detail="课程不存在")

    rows = (
        await db.execute(
            select(CourseMember, User)
            .join(User, CourseMember.user_id == User.id)
            .where(CourseMember.course_id == course.id, CourseMember.left_at.is_(None))
            .order_by(CourseMember.joined_at)
        )
    ).all()
    return [
        MemberOut(
            user_id=member.user_id,
            name=member_user.name,
            # 学生只能看到姓名，教师可看到账号信息
            email=member_user.email if is_owner else None,
            student_no=member_user.student_no if is_owner else None,
            member_role=member.member_role,
            joined_at=member.joined_at,
        )
        for member, member_user in rows
    ]


@router.delete("/{course_id}/members/{user_id}", status_code=status.HTTP_200_OK)
async def remove_member(
    course_id: str,
    user_id: str,
    ctx: AuthenticatedSession = Depends(require_teacher),
    db: AsyncSession = Depends(get_session),
) -> dict:
    course = await _load_course(db, course_id)
    _ensure_owner(course, ctx.user)
    member = await _active_membership(db, course.id, user_id)
    if member is None:
        raise HTTPException(status_code=404, detail="成员不存在")
    member.left_at = utcnow()
    db.add(member)
    await db.commit()
    return {"course_id": course.id, "user_id": user_id, "removed": True}


@router.post(
    "/{course_id}/invitations",
    response_model=InvitationOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_invitation(
    course_id: str,
    payload: InvitationCreateRequest,
    ctx: AuthenticatedSession = Depends(require_teacher),
    db: AsyncSession = Depends(get_session),
) -> InvitationOut:
    course = await _load_course(db, course_id)
    _ensure_owner(course, ctx.user)
    if course.status != "active":
        raise HTTPException(status_code=409, detail="课程已归档，不能生成邀请码")

    try:
        invitation, code = await course_service.create_invitation(
            db,
            course=course,
            creator=ctx.user,
            valid_days=payload.valid_days,
            max_uses=payload.max_uses,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await db.commit()
    return InvitationOut(
        id=invitation.id,
        code=code,
        code_prefix=invitation.code_prefix,
        valid_days=invitation.valid_days,
        max_uses=invitation.max_uses,
        used_count=invitation.used_count,
        expires_at=invitation.expires_at,
        status=invitation.status,
        created_at=invitation.created_at,
    )


@router.get("/{course_id}/invitations", response_model=list[InvitationOut])
async def list_invitations(
    course_id: str,
    ctx: AuthenticatedSession = Depends(require_teacher),
    db: AsyncSession = Depends(get_session),
) -> list[InvitationOut]:
    course = await _load_course(db, course_id)
    _ensure_owner(course, ctx.user)
    rows = (
        (
            await db.execute(
                select(CourseInvitation)
                .where(CourseInvitation.course_id == course.id)
                .order_by(CourseInvitation.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    now = utcnow()
    return [
        InvitationOut(
            id=inv.id,
            code=None,
            code_prefix=inv.code_prefix,
            valid_days=inv.valid_days,
            max_uses=inv.max_uses,
            used_count=inv.used_count,
            expires_at=inv.expires_at,
            status=course_service.display_invitation_status(inv, now),
            created_at=inv.created_at,
        )
        for inv in rows
    ]


@router.post(
    "/{course_id}/invitations/{invitation_id}/revoke",
    response_model=InvitationOut,
)
async def revoke_invitation(
    course_id: str,
    invitation_id: str,
    ctx: AuthenticatedSession = Depends(require_teacher),
    db: AsyncSession = Depends(get_session),
) -> InvitationOut:
    course = await _load_course(db, course_id)
    _ensure_owner(course, ctx.user)
    invitation = await course_service.revoke_invitation(
        db, course_id=course.id, invitation_id=invitation_id
    )
    if invitation is None:
        raise HTTPException(status_code=404, detail="邀请码不存在")
    return InvitationOut(
        id=invitation.id,
        code=None,
        code_prefix=invitation.code_prefix,
        valid_days=invitation.valid_days,
        max_uses=invitation.max_uses,
        used_count=invitation.used_count,
        expires_at=invitation.expires_at,
        status=course_service.display_invitation_status(invitation, utcnow()),
        created_at=invitation.created_at,
    )


@router.post("/join", response_model=JoinCourseResponse)
async def join_course(
    payload: JoinCourseRequest,
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> JoinCourseResponse:
    user = ctx.user
    if user.role != STUDENT:
        raise HTTPException(status_code=403, detail="仅学生可以通过邀请码加入课程")
    key = f"join|{user.id}"
    if join_limiter.is_locked(key):
        raise HTTPException(status_code=429, detail="尝试次数过多，请稍后再试")

    try:
        course, already = await course_service.join_course_by_code(
            db, user=user, raw_code=payload.code
        )
    except InvitationInvalidError as exc:
        join_limiter.record_failure(key)
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    enriched = await course_service.enrich_courses(
        db, [course], viewer_id=user.id
    )
    return JoinCourseResponse(course=enriched[0], already_member=already)


@router.post("/{course_id}/leave", status_code=status.HTTP_200_OK)
async def leave_course(
    course_id: str,
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> dict:
    user = ctx.user
    if user.role != STUDENT:
        raise HTTPException(status_code=403, detail="仅学生可以退出课程")
    course = await _load_course(db, course_id)
    member = await _active_membership(db, course.id, user.id)
    if member is None:
        raise HTTPException(status_code=404, detail="尚未加入该课程")
    member.left_at = utcnow()
    db.add(member)
    await db.commit()
    return {"course_id": course.id, "left": True}
