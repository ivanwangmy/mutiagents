from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_admin
from app.core.config import settings
from app.core.logging import get_logger
from app.db.session import get_session
from app.models import (
    College,
    CurriculumCourse,
    CurriculumPrerequisite,
    CurriculumVersion,
    Major,
    School,
    StoredFile,
)
from app.schemas.curriculum import (
    CollegeCreateRequest,
    CollegeOut,
    CurriculumCourseCreateRequest,
    CurriculumCourseOut,
    CurriculumCourseUpdateRequest,
    CurriculumVersionCreateRequest,
    CurriculumVersionDetailOut,
    CurriculumVersionSummaryOut,
    CurriculumVersionUpdateRequest,
    MajorCreateRequest,
    MajorOut,
    MajorUpdateRequest,
    PrerequisiteCreateRequest,
    PublishRequest,
    SchoolOut,
)
from app.security.sessions import AuthenticatedSession
from app.security.timeutil import utcnow
from app.services import curriculum_service
from app.services.curriculum_parser import CurriculumParseError
from app.services.curriculum_service import CurriculumStateError

logger = get_logger(__name__)
router = APIRouter(prefix="/admin", tags=["admin-curriculum"])


def _bad_state(exc: Exception) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))


async def _load_school(db: AsyncSession, ctx: AuthenticatedSession) -> School:
    school = await db.get(School, ctx.user.school_id)
    if school is None or school.deleted_at is not None:
        raise HTTPException(status_code=404, detail="学校不存在")
    return school


async def _load_major(
    db: AsyncSession, major_id: str, school_id: str
) -> Major:
    major = await db.get(Major, major_id)
    if (
        major is None
        or major.deleted_at is not None
        or major.school_id != school_id
    ):
        raise HTTPException(status_code=404, detail="专业不存在")
    return major


async def _load_version(
    db: AsyncSession, version_id: str, school_id: str
) -> CurriculumVersion:
    version = await db.get(CurriculumVersion, version_id)
    if (
        version is None
        or version.deleted_at is not None
        or version.school_id != school_id
    ):
        raise HTTPException(status_code=404, detail="培养方案版本不存在")
    return version


async def _load_course(
    db: AsyncSession, course_id: str, school_id: str
) -> tuple[CurriculumCourse, CurriculumVersion]:
    course = await db.get(CurriculumCourse, course_id)
    if course is None:
        raise HTTPException(status_code=404, detail="课程条目不存在")
    version = await db.get(CurriculumVersion, course.curriculum_version_id)
    if (
        version is None
        or version.deleted_at is not None
        or version.school_id != school_id
    ):
        raise HTTPException(status_code=404, detail="课程条目不存在")
    return course, version


async def _detail(db: AsyncSession, version: CurriculumVersion) -> dict:
    major = await db.get(Major, version.major_id)
    return await curriculum_service.build_version_detail(
        db, version=version, major_name=major.name if major else ""
    )


async def _major_payloads(
    db: AsyncSession, majors: list[Major]
) -> list[dict]:
    if not majors:
        return []
    college_ids = {major.college_id for major in majors}
    colleges = dict(
        (
            await db.execute(
                select(College.id, College.name).where(College.id.in_(college_ids))
            )
        ).all()
    )
    major_ids = [major.id for major in majors]
    version_counts = dict(
        (
            await db.execute(
                select(CurriculumVersion.major_id, func.count())
                .where(
                    CurriculumVersion.major_id.in_(major_ids),
                    CurriculumVersion.deleted_at.is_(None),
                )
                .group_by(CurriculumVersion.major_id)
            )
        ).all()
    )
    published_counts = dict(
        (
            await db.execute(
                select(CurriculumVersion.major_id, func.count())
                .where(
                    CurriculumVersion.major_id.in_(major_ids),
                    CurriculumVersion.deleted_at.is_(None),
                    CurriculumVersion.status == "published",
                )
                .group_by(CurriculumVersion.major_id)
            )
        ).all()
    )
    return [
        {
            "id": major.id,
            "name": major.name,
            "code": major.code,
            "college_id": major.college_id,
            "college_name": colleges.get(major.college_id, ""),
            "degree": major.degree,
            "duration_years": major.duration_years,
            "status": major.status,
            "version_count": int(version_counts.get(major.id, 0)),
            "published_count": int(published_counts.get(major.id, 0)),
        }
        for major in majors
    ]


@router.get("/school", response_model=SchoolOut)
async def current_school(
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> SchoolOut:
    school = await _load_school(db, ctx)
    colleges = (
        (
            await db.execute(
                select(College)
                .where(
                    College.school_id == school.id,
                    College.deleted_at.is_(None),
                )
                .order_by(College.name)
            )
        )
        .scalars()
        .all()
    )
    return SchoolOut(
        id=school.id,
        name=school.name,
        code=school.code,
        city=school.city,
        colleges=[CollegeOut.model_validate(item) for item in colleges],
    )


@router.post(
    "/colleges", response_model=CollegeOut, status_code=status.HTTP_201_CREATED
)
async def create_college(
    payload: CollegeCreateRequest,
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> CollegeOut:
    school = await _load_school(db, ctx)
    name = payload.name.strip()
    exists = (
        await db.execute(
            select(College).where(
                College.school_id == school.id, College.name == name
            )
        )
    ).scalar_one_or_none()
    if exists is not None:
        raise HTTPException(status_code=409, detail="学院已存在")
    college = College(
        school_id=school.id,
        name=name,
        code=payload.code.strip() if payload.code else None,
    )
    db.add(college)
    await db.commit()
    return CollegeOut.model_validate(college)


@router.get("/majors", response_model=list[MajorOut])
async def list_majors(
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> list[MajorOut]:
    majors = (
        (
            await db.execute(
                select(Major)
                .where(
                    Major.school_id == ctx.user.school_id,
                    Major.deleted_at.is_(None),
                )
                .order_by(Major.name)
            )
        )
        .scalars()
        .all()
    )
    return [MajorOut(**item) for item in await _major_payloads(db, list(majors))]


@router.post(
    "/majors", response_model=MajorOut, status_code=status.HTTP_201_CREATED
)
async def create_major(
    payload: MajorCreateRequest,
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> MajorOut:
    school = await _load_school(db, ctx)
    name = payload.name.strip()
    college: College | None = None
    if payload.college_id:
        college = await db.get(College, payload.college_id)
        if college is None or college.school_id != school.id:
            raise HTTPException(status_code=400, detail="学院不存在")
    elif payload.college_name and payload.college_name.strip():
        college_name = payload.college_name.strip()
        college = (
            await db.execute(
                select(College).where(
                    College.school_id == school.id, College.name == college_name
                )
            )
        ).scalar_one_or_none()
        if college is None:
            college = College(school_id=school.id, name=college_name)
            db.add(college)
            await db.flush()
    else:
        raise HTTPException(status_code=400, detail="请选择或填写所属学院")

    major = Major(
        school_id=school.id,
        college_id=college.id,
        name=name,
        code=payload.code.strip() if payload.code else None,
        degree=payload.degree.strip() if payload.degree else None,
        duration_years=payload.duration_years,
        status="active",
    )
    db.add(major)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="同一学院下专业名称或代码已存在") from exc
    payloads = await _major_payloads(db, [major])
    return MajorOut(**payloads[0])


@router.patch("/majors/{major_id}", response_model=MajorOut)
async def update_major(
    major_id: str,
    payload: MajorUpdateRequest,
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> MajorOut:
    major = await _load_major(db, major_id, ctx.user.school_id)
    data = payload.model_dump(exclude_unset=True)
    for key in ("name", "code", "degree"):
        if key in data and data[key] is not None:
            setattr(major, key, data[key].strip() or None)
    if "duration_years" in data:
        major.duration_years = data["duration_years"]
    if "status" in data and data["status"]:
        major.status = data["status"]
    db.add(major)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="专业名称或代码已存在") from exc
    payloads = await _major_payloads(db, [major])
    return MajorOut(**payloads[0])


@router.get(
    "/majors/{major_id}/curriculum-versions",
    response_model=list[CurriculumVersionSummaryOut],
)
async def list_versions(
    major_id: str,
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> list[CurriculumVersionSummaryOut]:
    await _load_major(db, major_id, ctx.user.school_id)
    versions = (
        (
            await db.execute(
                select(CurriculumVersion)
                .where(
                    CurriculumVersion.major_id == major_id,
                    CurriculumVersion.deleted_at.is_(None),
                )
                .order_by(CurriculumVersion.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    payloads = await curriculum_service.build_version_summaries(db, list(versions))
    return [CurriculumVersionSummaryOut(**item) for item in payloads]


@router.post(
    "/majors/{major_id}/curriculum-versions",
    response_model=CurriculumVersionSummaryOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_version(
    major_id: str,
    payload: CurriculumVersionCreateRequest,
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> CurriculumVersionSummaryOut:
    major = await _load_major(db, major_id, ctx.user.school_id)
    version = CurriculumVersion(
        school_id=major.school_id,
        major_id=major.id,
        version_code=payload.version_code.strip(),
        title=payload.title.strip(),
        total_credits=(
            Decimal(str(payload.total_credits))
            if payload.total_credits is not None
            else None
        ),
        duration_years=payload.duration_years or major.duration_years,
        degree=payload.degree or major.degree,
        status="draft",
        parse_status="none",
        created_by=ctx.user.id,
    )
    db.add(version)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="该专业下版本号已存在") from exc
    payloads = await curriculum_service.build_version_summaries(db, [version])
    return CurriculumVersionSummaryOut(**payloads[0])


@router.get(
    "/curriculum-versions/{version_id}",
    response_model=CurriculumVersionDetailOut,
)
async def get_version(
    version_id: str,
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> CurriculumVersionDetailOut:
    version = await _load_version(db, version_id, ctx.user.school_id)
    return CurriculumVersionDetailOut(**await _detail(db, version))


@router.patch(
    "/curriculum-versions/{version_id}",
    response_model=CurriculumVersionDetailOut,
)
async def update_version(
    version_id: str,
    payload: CurriculumVersionUpdateRequest,
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> CurriculumVersionDetailOut:
    version = await _load_version(db, version_id, ctx.user.school_id)
    try:
        curriculum_service.ensure_editable(version)
    except CurriculumStateError as exc:
        raise _bad_state(exc) from exc

    data = payload.model_dump(exclude_unset=True)
    for key in ("title", "objectives", "graduation_requirements", "degree"):
        if key in data:
            value = data[key]
            if value is not None:
                value = value.strip() or None
            setattr(version, key, value)
    if "total_credits" in data:
        version.total_credits = (
            Decimal(str(data["total_credits"]))
            if data["total_credits"] is not None
            else None
        )
    if "duration_years" in data:
        version.duration_years = data["duration_years"]
    db.add(version)
    await db.commit()
    return CurriculumVersionDetailOut(**await _detail(db, version))


@router.delete("/curriculum-versions/{version_id}", status_code=status.HTTP_200_OK)
async def archive_version(
    version_id: str,
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> dict:
    version = await _load_version(db, version_id, ctx.user.school_id)
    if version.status == "published":
        raise HTTPException(status_code=409, detail="已发布版本不能删除，只能保留为历史版本")
    version.status = "archived"
    version.deleted_at = utcnow()
    db.add(version)
    await db.commit()
    return {"id": version.id, "status": version.status}


@router.post(
    "/curriculum-versions/{version_id}/upload",
    response_model=CurriculumVersionDetailOut,
)
async def upload_and_parse(
    version_id: str,
    file: UploadFile = File(...),
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> CurriculumVersionDetailOut:
    version = await _load_version(db, version_id, ctx.user.school_id)
    try:
        curriculum_service.ensure_editable(version)
    except CurriculumStateError as exc:
        raise _bad_state(exc) from exc

    content = await file.read(settings.curriculum_max_upload_bytes + 1)
    if len(content) > settings.curriculum_max_upload_bytes:
        limit_mb = settings.curriculum_max_upload_bytes // (1024 * 1024)
        raise HTTPException(status_code=413, detail=f"文件超过 {limit_mb} MB 上限")

    try:
        record = await curriculum_service.save_source_file(
            db,
            version=version,
            admin=ctx.user,
            filename=file.filename or "curriculum",
            content=content,
        )
        await db.commit()
        parsed = await curriculum_service.parse_version_with_file(
            db, version=version, file=record, path=settings.upload_root_path / record.storage_key
        )
    except CurriculumStateError as exc:
        raise _bad_state(exc) from exc
    except CurriculumParseError as exc:
        await curriculum_service.mark_parse_failed(db, version=version, message=str(exc))
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    logger.info(
        "培养方案上传解析 version=%s courses=%s operator=%s",
        version.id,
        len(parsed.courses),
        ctx.user.email,
    )
    return CurriculumVersionDetailOut(**await _detail(db, version))


@router.post(
    "/curriculum-versions/{version_id}/parse",
    response_model=CurriculumVersionDetailOut,
)
async def reparse(
    version_id: str,
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> CurriculumVersionDetailOut:
    version = await _load_version(db, version_id, ctx.user.school_id)
    if not version.source_file_id:
        raise HTTPException(status_code=400, detail="该版本还没有上传原件")
    try:
        record, path = await curriculum_service.read_source_file(
            db, version.source_file_id
        )
        await curriculum_service.parse_version_with_file(
            db, version=version, file=record, path=path
        )
    except CurriculumStateError as exc:
        raise _bad_state(exc) from exc
    except CurriculumParseError as exc:
        await curriculum_service.mark_parse_failed(db, version=version, message=str(exc))
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return CurriculumVersionDetailOut(**await _detail(db, version))


@router.post(
    "/curriculum-versions/{version_id}/publish",
    response_model=CurriculumVersionDetailOut,
)
async def publish(
    version_id: str,
    payload: PublishRequest | None = None,
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> CurriculumVersionDetailOut:
    version = await _load_version(db, version_id, ctx.user.school_id)
    try:
        await curriculum_service.publish_version(db, version=version, admin=ctx.user)
    except CurriculumStateError as exc:
        raise _bad_state(exc) from exc
    if payload and payload.note:
        logger.info(
            "培养方案发布备注 version=%s note=%s operator=%s",
            version.id,
            payload.note,
            ctx.user.email,
        )
    return CurriculumVersionDetailOut(**await _detail(db, version))


@router.post(
    "/curriculum-versions/{version_id}/courses",
    response_model=CurriculumCourseOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_course(
    version_id: str,
    payload: CurriculumCourseCreateRequest,
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> CurriculumCourseOut:
    version = await _load_version(db, version_id, ctx.user.school_id)
    try:
        curriculum_service.ensure_editable(version)
    except CurriculumStateError as exc:
        raise _bad_state(exc) from exc

    course = CurriculumCourse(
        curriculum_version_id=version.id,
        name=payload.name.strip(),
        category=payload.category,
        course_code=payload.course_code.strip() if payload.course_code else None,
        credits=(
            Decimal(str(payload.credits)) if payload.credits is not None else None
        ),
        total_hours=payload.total_hours,
        theory_hours=payload.theory_hours,
        lab_hours=payload.lab_hours,
        computer_hours=payload.computer_hours,
        practice_hours=payload.practice_hours,
        suggested_term=(
            payload.suggested_term.strip() if payload.suggested_term else None
        ),
        description=payload.description,
        status="confirmed",
        uncertain_fields=[],
        source_evidence={"source": "manual"},
    )
    db.add(course)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="该版本下已存在同名课程") from exc

    detail = await _detail(db, version)
    target = next(item for item in detail["courses"] if item["id"] == course.id)
    return CurriculumCourseOut(**target)


@router.post(
    "/curriculum-versions/{version_id}/confirm-all",
    response_model=CurriculumVersionDetailOut,
)
async def confirm_all_courses(
    version_id: str,
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> CurriculumVersionDetailOut:
    version = await _load_version(db, version_id, ctx.user.school_id)
    try:
        curriculum_service.ensure_editable(version)
    except CurriculumStateError as exc:
        raise _bad_state(exc) from exc
    courses = (
        (
            await db.execute(
                select(CurriculumCourse).where(
                    CurriculumCourse.curriculum_version_id == version.id
                )
            )
        )
        .scalars()
        .all()
    )
    for course in courses:
        if course.status != "confirmed":
            course.status = "confirmed"
            db.add(course)
    await db.commit()
    logger.info(
        "培养方案批量确认 version=%s courses=%s operator=%s",
        version.id,
        len(courses),
        ctx.user.email,
    )
    return CurriculumVersionDetailOut(**await _detail(db, version))


@router.patch("/curriculum-courses/{course_id}", response_model=CurriculumCourseOut)
async def update_course(
    course_id: str,
    payload: CurriculumCourseUpdateRequest,
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> CurriculumCourseOut:
    course, version = await _load_course(db, course_id, ctx.user.school_id)
    try:
        curriculum_service.ensure_editable(version)
    except CurriculumStateError as exc:
        raise _bad_state(exc) from exc

    data = payload.model_dump(exclude_unset=True)
    for key in (
        "name",
        "category",
        "course_code",
        "suggested_term",
        "description",
    ):
        if key in data:
            value = data[key]
            if isinstance(value, str):
                value = value.strip() or None
            if key == "name" and not value:
                raise HTTPException(status_code=400, detail="课程名称不能为空")
            if key == "category" and not value:
                raise HTTPException(status_code=400, detail="课程类别不能为空")
            setattr(course, key, value)
    for key in (
        "credits",
        "total_hours",
        "theory_hours",
        "lab_hours",
        "computer_hours",
        "practice_hours",
    ):
        if key in data:
            value = data[key]
            if key == "credits" and value is not None:
                value = Decimal(str(value))
            setattr(course, key, value)
    if payload.status is not None:
        course.status = payload.status

    if course.category and course.category != "unclassified":
        course.uncertain_fields = [
            item for item in (course.uncertain_fields or []) if item != "category"
        ]
    if course.credits is not None:
        course.uncertain_fields = [
            item for item in (course.uncertain_fields or []) if item != "credits"
        ]
    if course.total_hours is not None:
        course.uncertain_fields = [
            item for item in (course.uncertain_fields or []) if item != "total_hours"
        ]
    if course.suggested_term:
        course.uncertain_fields = [
            item
            for item in (course.uncertain_fields or [])
            if item != "suggested_term"
        ]

    db.add(course)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="该版本下已存在同名课程") from exc

    detail = await _detail(db, version)
    target = next(item for item in detail["courses"] if item["id"] == course.id)
    return CurriculumCourseOut(**target)


@router.delete("/curriculum-courses/{course_id}", status_code=status.HTTP_200_OK)
async def delete_course(
    course_id: str,
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> dict:
    course, version = await _load_course(db, course_id, ctx.user.school_id)
    try:
        curriculum_service.ensure_editable(version)
    except CurriculumStateError as exc:
        raise _bad_state(exc) from exc
    await db.delete(course)
    await db.commit()
    return {"id": course_id, "deleted": True}


@router.post(
    "/curriculum-courses/{course_id}/prerequisites",
    response_model=CurriculumVersionDetailOut,
)
async def add_prerequisite(
    course_id: str,
    payload: PrerequisiteCreateRequest,
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> CurriculumVersionDetailOut:
    course, version = await _load_course(db, course_id, ctx.user.school_id)
    try:
        curriculum_service.ensure_editable(version)
        await curriculum_service.create_prerequisite(
            db,
            course=course,
            prerequisite_course_id=payload.prerequisite_course_id,
            note=payload.note,
        )
    except CurriculumStateError as exc:
        raise _bad_state(exc) from exc
    return CurriculumVersionDetailOut(**await _detail(db, version))


@router.delete(
    "/curriculum-prerequisites/{prerequisite_id}",
    response_model=CurriculumVersionDetailOut,
)
async def delete_prerequisite(
    prerequisite_id: str,
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> CurriculumVersionDetailOut:
    row = await db.get(CurriculumPrerequisite, prerequisite_id)
    if row is None:
        raise HTTPException(status_code=404, detail="先修关系不存在")
    course, version = await _load_course(
        db, row.curriculum_course_id, ctx.user.school_id
    )
    try:
        curriculum_service.ensure_editable(version)
    except CurriculumStateError as exc:
        raise _bad_state(exc) from exc
    await db.delete(row)
    await db.commit()
    return CurriculumVersionDetailOut(**await _detail(db, version))


@router.get("/files/{file_id}/download")
async def download_source_file(
    file_id: str,
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> FileResponse:
    record = await db.get(StoredFile, file_id)
    if (
        record is None
        or record.deleted_at is not None
        or record.purpose != "curriculum"
        or record.school_id != ctx.user.school_id
    ):
        raise HTTPException(status_code=404, detail="原件不存在")
    path = (settings.upload_root_path / record.storage_key).resolve()
    if not str(path).startswith(str(settings.upload_root_path)):
        raise HTTPException(status_code=400, detail="原件路径非法")
    if not path.exists():
        raise HTTPException(status_code=404, detail="原件文件已丢失")
    return FileResponse(
        path=path,
        media_type=record.mime,
        filename=record.original_name,
    )
