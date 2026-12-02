from __future__ import annotations

from typing import Literal

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_session, require_admin, require_teacher
from app.core.config import settings
from app.db.session import get_session
from app.models import (
    Course,
    CurriculumVersion,
    KnowledgeLink,
    KnowledgePoint,
    KnowledgeSource,
)
from app.schemas.knowledge import (
    KnowledgeLinkCreateRequest,
    KnowledgeLinkOut,
    KnowledgeLinkReviewRequest,
    KnowledgePointCreateRequest,
    KnowledgePointOut,
    KnowledgePointReviewRequest,
    KnowledgePointUpdateRequest,
    KnowledgeReviewRequest,
    KnowledgeSearchResponse,
    KnowledgeSourceDetailOut,
    KnowledgeSourceOut,
    SourceType,
)
from app.security.sessions import AuthenticatedSession
from app.services import knowledge_service, knowledge_search
from app.services.curriculum_parser import CurriculumParseError
from app.services.knowledge_service import KnowledgeError


router = APIRouter(prefix="/knowledge", tags=["knowledge"])
admin_router = APIRouter(prefix="/admin/knowledge", tags=["admin-knowledge"])


def _error(exc: Exception, *, status_code: int = 400) -> HTTPException:
    return HTTPException(status_code=status_code, detail=str(exc))


async def _source(
    db: AsyncSession, source_id: str, school_id: str
) -> KnowledgeSource:
    source = await db.get(KnowledgeSource, source_id)
    if (
        source is None
        or source.deleted_at is not None
        or source.school_id != school_id
    ):
        raise HTTPException(status_code=404, detail="知识来源不存在")
    return source


async def _point(
    db: AsyncSession, point_id: str, school_id: str
) -> KnowledgePoint:
    point = await db.get(KnowledgePoint, point_id)
    if point is None or point.school_id != school_id:
        raise HTTPException(status_code=404, detail="知识点不存在")
    return point


async def _version(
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


async def _read_upload(file: UploadFile) -> bytes:
    content = await file.read(settings.curriculum_max_upload_bytes + 1)
    if len(content) > settings.curriculum_max_upload_bytes:
        limit_mb = settings.curriculum_max_upload_bytes // (1024 * 1024)
        raise HTTPException(status_code=413, detail=f"文件超过 {limit_mb} MB 上限")
    return content


@router.get("/search", response_model=KnowledgeSearchResponse)
async def search(
    q: str = Query(min_length=1, max_length=300),
    mode: Literal["keyword", "semantic", "hybrid"] = "hybrid",
    sort: Literal["relevance", "newest", "oldest", "course", "source"] = "relevance",
    limit: int = Query(default=10, ge=1, le=20),
    min_score: float = Query(default=0.12, ge=0, le=1),
    school_id: str | None = None,
    major_id: str | None = None,
    course_id: str | None = None,
    source_id: str | None = None,
    source_type: SourceType | None = None,
    review_status: Literal["pending", "approved", "rejected"] | None = None,
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> dict:
    if ctx.user.role != "platform_admin" and review_status not in {None, "approved"}:
        raise HTTPException(status_code=403, detail="只能检索已审核专业知识")
    if school_id and school_id != ctx.user.school_id:
        raise HTTPException(status_code=403, detail="不能检索其他学校")
    try:
        return await knowledge_search.search_knowledge(
            db,
            user=ctx.user,
            query=q,
            mode=mode,
            top_k=limit,
            min_score=min_score,
            sort=sort,
            school_id=school_id,
            major_id=major_id,
            course_id=course_id,
            source_id=source_id,
            source_type=source_type,
            review_status=review_status,
        )
    except knowledge_search.KnowledgeSearchError as exc:
        raise _error(exc) from exc


@router.post(
    "/sources/upload",
    response_model=KnowledgeSourceOut,
    status_code=status.HTTP_201_CREATED,
)
async def teacher_upload(
    file: UploadFile = File(...),
    course_id: str = Form(...),
    title: str | None = Form(default=None),
    source_type: SourceType = Form(default="course_material"),
    source_version: str | None = Form(default=None),
    ctx: AuthenticatedSession = Depends(require_teacher),
    db: AsyncSession = Depends(get_session),
) -> KnowledgeSourceOut:
    try:
        source = await knowledge_service.save_material(
            db,
            user=ctx.user,
            major_id=None,
            course_id=course_id,
            title=title,
            source_type=source_type,
            source_version=source_version,
            filename=file.filename or "material",
            content=await _read_upload(file),
        )
    except CurriculumParseError as exc:
        raise _error(exc, status_code=422) from exc
    except KnowledgeError as exc:
        raise _error(exc) from exc
    return KnowledgeSourceOut(**(await knowledge_service.source_payloads(db, [source]))[0])


@router.get("/sources", response_model=list[KnowledgeSourceOut])
async def teacher_sources(
    ctx: AuthenticatedSession = Depends(require_teacher),
    db: AsyncSession = Depends(get_session),
) -> list[KnowledgeSourceOut]:
    sources = list(
        (
            (
                await db.execute(
                    select(KnowledgeSource)
                    .where(
                        KnowledgeSource.uploaded_by == ctx.user.id,
                        KnowledgeSource.deleted_at.is_(None),
                    )
                    .order_by(KnowledgeSource.created_at.desc())
                )
            )
            .scalars()
            .all()
        )
    )
    return [
        KnowledgeSourceOut(**item)
        for item in await knowledge_service.source_payloads(db, sources)
    ]


@router.get("/sources/{source_id}", response_model=KnowledgeSourceDetailOut)
async def teacher_source_detail(
    source_id: str,
    ctx: AuthenticatedSession = Depends(require_teacher),
    db: AsyncSession = Depends(get_session),
) -> KnowledgeSourceDetailOut:
    source = await _source(db, source_id, ctx.user.school_id)
    allowed = source.uploaded_by == ctx.user.id
    if source.course_id and not allowed:
        course = await db.get(Course, source.course_id)
        allowed = bool(course and course.teacher_id == ctx.user.id)
    if not allowed:
        raise HTTPException(status_code=404, detail="知识来源不存在")
    return KnowledgeSourceDetailOut(
        **await knowledge_service.source_detail(db, source)
    )


@admin_router.get("/sources", response_model=list[KnowledgeSourceOut])
async def admin_sources(
    review_status: Literal["pending", "approved", "rejected"] | None = None,
    source_type: SourceType | None = None,
    major_id: str | None = None,
    course_id: str | None = None,
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> list[KnowledgeSourceOut]:
    conditions = [
        KnowledgeSource.school_id == ctx.user.school_id,
        KnowledgeSource.deleted_at.is_(None),
    ]
    if review_status:
        conditions.append(KnowledgeSource.review_status == review_status)
    if source_type:
        conditions.append(KnowledgeSource.source_type == source_type)
    if major_id:
        conditions.append(KnowledgeSource.major_id == major_id)
    if course_id:
        conditions.append(KnowledgeSource.course_id == course_id)
    sources = list(
        (
            (
                await db.execute(
                    select(KnowledgeSource)
                    .where(*conditions)
                    .order_by(KnowledgeSource.created_at.desc())
                    .limit(500)
                )
            )
            .scalars()
            .all()
        )
    )
    return [
        KnowledgeSourceOut(**item)
        for item in await knowledge_service.source_payloads(db, sources)
    ]


@admin_router.post(
    "/sources/upload",
    response_model=KnowledgeSourceOut,
    status_code=status.HTTP_201_CREATED,
)
async def admin_upload(
    file: UploadFile = File(...),
    major_id: str | None = Form(default=None),
    course_id: str | None = Form(default=None),
    title: str | None = Form(default=None),
    source_type: SourceType = Form(default="course_material"),
    source_version: str | None = Form(default=None),
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> KnowledgeSourceOut:
    try:
        source = await knowledge_service.save_material(
            db,
            user=ctx.user,
            major_id=major_id,
            course_id=course_id,
            title=title,
            source_type=source_type,
            source_version=source_version,
            filename=file.filename or "material",
            content=await _read_upload(file),
        )
    except CurriculumParseError as exc:
        raise _error(exc, status_code=422) from exc
    except KnowledgeError as exc:
        raise _error(exc) from exc
    return KnowledgeSourceOut(**(await knowledge_service.source_payloads(db, [source]))[0])


@admin_router.post(
    "/sources/import-curriculum/{version_id}", response_model=KnowledgeSourceOut
)
async def import_curriculum(
    version_id: str,
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> KnowledgeSourceOut:
    version = await _version(db, version_id, ctx.user.school_id)
    try:
        source = await knowledge_service.import_curriculum(
            db, version=version, admin=ctx.user
        )
    except KnowledgeError as exc:
        raise _error(exc, status_code=409) from exc
    return KnowledgeSourceOut(**(await knowledge_service.source_payloads(db, [source]))[0])


@admin_router.get("/sources/{source_id}", response_model=KnowledgeSourceDetailOut)
async def admin_source_detail(
    source_id: str,
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> KnowledgeSourceDetailOut:
    source = await _source(db, source_id, ctx.user.school_id)
    return KnowledgeSourceDetailOut(
        **await knowledge_service.source_detail(db, source)
    )


@admin_router.post("/sources/{source_id}/review", response_model=KnowledgeSourceOut)
async def review_source(
    source_id: str,
    payload: KnowledgeReviewRequest,
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> KnowledgeSourceOut:
    source = await _source(db, source_id, ctx.user.school_id)
    try:
        await knowledge_service.review_source(
            db, source=source, status=payload.status, admin=ctx.user
        )
    except KnowledgeError as exc:
        raise _error(exc, status_code=409) from exc
    return KnowledgeSourceOut(**(await knowledge_service.source_payloads(db, [source]))[0])


@admin_router.post(
    "/points", response_model=KnowledgePointOut, status_code=status.HTTP_201_CREATED
)
async def create_point(
    payload: KnowledgePointCreateRequest,
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> KnowledgePointOut:
    try:
        point = await knowledge_service.create_point(
            db, payload=payload, user=ctx.user
        )
    except KnowledgeError as exc:
        raise _error(exc) from exc
    return KnowledgePointOut(**knowledge_service._point_payload(point))


@admin_router.patch("/points/{point_id}", response_model=KnowledgePointOut)
async def update_point(
    point_id: str,
    payload: KnowledgePointUpdateRequest,
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> KnowledgePointOut:
    point = await _point(db, point_id, ctx.user.school_id)
    try:
        await knowledge_service.update_point(db, point=point, payload=payload)
    except KnowledgeError as exc:
        raise _error(exc) from exc
    return KnowledgePointOut(**knowledge_service._point_payload(point))


@admin_router.post("/points/{point_id}/review", response_model=KnowledgePointOut)
async def review_point(
    point_id: str,
    payload: KnowledgePointReviewRequest,
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> KnowledgePointOut:
    point = await _point(db, point_id, ctx.user.school_id)
    try:
        await knowledge_service.review_point(
            db, point=point, status=payload.status, admin=ctx.user
        )
    except KnowledgeError as exc:
        raise _error(exc, status_code=409) from exc
    return KnowledgePointOut(**knowledge_service._point_payload(point))


@admin_router.post(
    "/links", response_model=KnowledgeLinkOut, status_code=status.HTTP_201_CREATED
)
async def create_link(
    payload: KnowledgeLinkCreateRequest,
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> KnowledgeLinkOut:
    try:
        link = await knowledge_service.create_link(
            db,
            from_point_id=payload.from_point_id,
            to_point_id=payload.to_point_id,
            relation_type=payload.relation_type,
            evidence=payload.evidence,
            user=ctx.user,
        )
    except KnowledgeError as exc:
        raise _error(exc) from exc
    return KnowledgeLinkOut(
        id=link.id,
        from_point_id=link.from_point_id,
        to_point_id=link.to_point_id,
        relation_type=link.relation_type,
        evidence=link.evidence,
        status=link.status,
    )


@admin_router.post("/links/{link_id}/review", response_model=KnowledgeLinkOut)
async def review_link(
    link_id: str,
    payload: KnowledgeLinkReviewRequest,
    ctx: AuthenticatedSession = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> KnowledgeLinkOut:
    link = await db.get(KnowledgeLink, link_id)
    if link is None:
        raise HTTPException(status_code=404, detail="知识关联不存在")
    try:
        await knowledge_service.review_link(
            db, link=link, status=payload.status, admin=ctx.user
        )
    except KnowledgeError as exc:
        raise _error(exc, status_code=409) from exc
    return KnowledgeLinkOut(
        id=link.id,
        from_point_id=link.from_point_id,
        to_point_id=link.to_point_id,
        relation_type=link.relation_type,
        evidence=link.evidence,
        status=link.status,
    )
