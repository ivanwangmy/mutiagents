"""第三轮新增接口：课程画像、知识点图谱、掌握证据与教学偏好。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_session, require_admin
from app.db.session import get_session
from app.models import (
    Course,
    CurriculumCourse,
    CurriculumVersion,
    KnowledgePoint,
    User,
)
from app.schemas.teaching import (
    CourseProfileCompletenessOut,
    CourseProfileOut,
    CourseProfileUpdateRequest,
    LearnerPreferenceOut,
    LearnerPreferenceUpdateRequest,
)
from app.security.sessions import AuthenticatedSession
from app.services import (
    course_profile_service,
    knowledge_graph_service,
    learning_evidence_service,
    learning_service,
    preference_service,
)

router = APIRouter(tags=["teaching"])


def _error(exc: Exception, *, status_code: int = 400) -> HTTPException:
    return HTTPException(status_code=status_code, detail=str(exc))


async def _version(
    db: AsyncSession, version_id: str, user: User
) -> CurriculumVersion:
    version = await db.get(CurriculumVersion, version_id)
    if (
        version is None
        or version.deleted_at is not None
        or version.school_id != user.school_id
    ):
        raise HTTPException(status_code=404, detail="培养方案版本不存在")
    if user.role != "platform_admin" and version.status != "published":
        raise HTTPException(status_code=404, detail="培养方案版本未发布")
    return version


async def _profile(
    db: AsyncSession, curriculum_course_id: str, user: User
):
    from app.models import CourseProfile

    profile = (
        await db.execute(
            select(CourseProfile).where(
                CourseProfile.curriculum_course_id == curriculum_course_id,
                CourseProfile.school_id == user.school_id,
            )
        )
    ).scalar_one_or_none()
    if profile is None:
        raise HTTPException(status_code=404, detail="课程画像不存在")
    if user.role != "platform_admin":
        version = await db.get(CurriculumVersion, profile.curriculum_version_id)
        if version is None or version.status != "published" or version.deleted_at:
            raise HTTPException(status_code=404, detail="课程画像不存在")
    return profile


async def _can_edit_profile(
    db: AsyncSession, *, user: User, curriculum_course_id: str
) -> bool:
    if user.role == "platform_admin":
        return True
    taught = (
        await db.execute(
            select(Course.id).where(
                Course.curriculum_course_id == curriculum_course_id,
                Course.teacher_id == user.id,
                Course.deleted_at.is_(None),
            )
        )
    ).scalars().first()
    return taught is not None


@router.get("/course-profiles", response_model=list[CourseProfileOut])
async def list_course_profiles(
    curriculum_version_id: str = Query(min_length=1, max_length=36),
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> list[CourseProfileOut]:
    version = await _version(db, curriculum_version_id, ctx.user)
    if ctx.user.role == "platform_admin":
        profiles = await course_profile_service.ensure_profiles_for_version(
            db, version=version
        )
    else:
        from app.models import CourseProfile

        profiles = list(
            (
                await db.execute(
                    select(CourseProfile).where(
                        CourseProfile.curriculum_version_id == version.id
                    )
                )
            )
            .scalars()
            .all()
        )
    return [
        CourseProfileOut(**await course_profile_service.build_profile_payload(db, item))
        for item in profiles
    ]


@router.get(
    "/course-profiles/by-curriculum-course/{curriculum_course_id}",
    response_model=CourseProfileOut,
)
async def get_course_profile(
    curriculum_course_id: str,
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> CourseProfileOut:
    profile = await _profile(db, curriculum_course_id, ctx.user)
    return CourseProfileOut(
        **await course_profile_service.build_profile_payload(db, profile)
    )


@router.put(
    "/course-profiles/by-curriculum-course/{curriculum_course_id}",
    response_model=CourseProfileOut,
)
async def update_course_profile(
    curriculum_course_id: str,
    payload: CourseProfileUpdateRequest,
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> CourseProfileOut:
    if not await _can_edit_profile(
        db, user=ctx.user, curriculum_course_id=curriculum_course_id
    ):
        raise HTTPException(status_code=403, detail="无权维护该课程画像")
    profile = await _profile(db, curriculum_course_id, ctx.user)
    try:
        await course_profile_service.update_profile(
            db,
            profile=profile,
            payload=payload.model_dump(exclude_unset=True),
            user=ctx.user,
        )
    except course_profile_service.CourseProfileError as exc:
        raise _error(exc) from exc
    return CourseProfileOut(
        **await course_profile_service.build_profile_payload(db, profile)
    )


@router.get(
    "/course-profiles/completeness",
    response_model=CourseProfileCompletenessOut,
)
async def profile_completeness(
    version_id: str = Query(min_length=1, max_length=36),
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> CourseProfileCompletenessOut:
    version = await _version(db, version_id, ctx.user)
    profiles = await course_profile_service.ensure_profiles_for_version(
        db, version=version
    )
    payloads = [
        await course_profile_service.build_profile_payload(db, item) for item in profiles
    ]
    complete = [item for item in payloads if not item["missing_fields"]]
    average = (
        round(sum(item["completeness"] for item in payloads) / len(payloads), 3)
        if payloads
        else 0.0
    )
    return CourseProfileCompletenessOut(
        curriculum_version_id=version.id,
        total=len(payloads),
        complete=len(complete),
        incomplete=len(payloads) - len(complete),
        average_completeness=average,
        profiles=[
            {
                "curriculum_course_id": item["curriculum_course_id"],
                "course_name": item["curriculum_course_name"],
                "completeness": item["completeness"],
                "missing_fields": item["missing_fields"],
                "status": item["status"],
            }
            for item in payloads
        ],
    )


@router.get("/knowledge/points/{point_id}/graph")
async def point_graph(
    point_id: str,
    include_candidate: bool = False,
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> dict:
    point = await db.get(KnowledgePoint, point_id)
    if point is None or point.school_id != ctx.user.school_id:
        raise HTTPException(status_code=404, detail="知识点不存在")
    if not await knowledge_graph_service.point_visible(
        db, user=ctx.user, point=point
    ):
        raise HTTPException(status_code=404, detail="知识点不存在")
    if include_candidate and ctx.user.role not in {"platform_admin", "teacher"}:
        raise HTTPException(status_code=403, detail="学生不能查看未审核知识关系")
    payload = await knowledge_graph_service.get_point_relations(
        db, point_id=point_id, approved_only=not include_candidate, limit=5
    )
    if not include_candidate or ctx.user.role not in {"platform_admin", "teacher"}:
        payload["candidates"] = []
    return payload


@router.get("/knowledge/course-prerequisites/{curriculum_course_id}")
async def course_prerequisites(
    curriculum_course_id: str,
    include_candidate: bool = False,
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> dict:
    course = await db.get(CurriculumCourse, curriculum_course_id)
    if course is None:
        raise HTTPException(status_code=404, detail="培养方案课程不存在")
    version = await db.get(CurriculumVersion, course.curriculum_version_id)
    if version is None or version.school_id != ctx.user.school_id or version.deleted_at:
        raise HTTPException(status_code=404, detail="培养方案课程不存在")
    if ctx.user.role != "platform_admin" and version.status != "published":
        raise HTTPException(status_code=404, detail="培养方案课程不存在")
    if include_candidate and ctx.user.role not in {"platform_admin", "teacher"}:
        raise HTTPException(status_code=403, detail="学生不能查看未审核先修关系")
    return await knowledge_graph_service.get_course_prerequisites(
        db,
        curriculum_course_id=curriculum_course_id,
        approved_only=not include_candidate,
    )


@router.get("/teaching/evidence")
async def teaching_evidence(
    course_id: str = Query(min_length=1, max_length=36),
    student_id: str | None = Query(default=None, max_length=36),
    days: int = Query(default=180, ge=1, le=365),
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> dict:
    subject_id = student_id or (
        ctx.user.id if ctx.user.role == "student" else None
    )
    if subject_id is None:
        raise HTTPException(status_code=400, detail="教师或管理员查询时必须指定 student_id")
    try:
        payload = await learning_evidence_service.student_evidence_payload(
            db,
            actor=ctx.user,
            student_id=subject_id,
            course_id=course_id,
            days=days,
        )
    except learning_evidence_service.EvidenceAccessError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    await learning_service.log_access(
        db,
        actor=ctx.user,
        scope="personal" if ctx.user.id == subject_id else "class",
        purpose="teaching_evidence",
        endpoint="GET /api/teaching/evidence",
        course_id=course_id,
        subject_student_id=subject_id,
        result_count=len(payload.get("evidence") or []),
    )
    payload["caller"] = {
        "user_id": ctx.user.id,
        "role": ctx.user.role,
        "school_id": ctx.user.school_id,
    }
    return payload


@router.get("/teaching/preferences", response_model=LearnerPreferenceOut)
async def get_preference(
    course_id: str | None = Query(default=None, max_length=36),
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> LearnerPreferenceOut:
    payload = await preference_service.get_preference(
        db, user_id=ctx.user.id, course_id=course_id
    )
    return LearnerPreferenceOut(**payload)


@router.put("/teaching/preferences", response_model=LearnerPreferenceOut)
async def set_preference(
    payload: LearnerPreferenceUpdateRequest,
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> LearnerPreferenceOut:
    try:
        row = await preference_service.set_preference(
            db,
            user=ctx.user,
            style=payload.style,
            preferences=payload.preferences,
            course_id=payload.course_id,
        )
    except preference_service.PreferenceError as exc:
        raise _error(exc, status_code=status.HTTP_403_FORBIDDEN) from exc
    return LearnerPreferenceOut(**preference_service.preference_payload(row))
