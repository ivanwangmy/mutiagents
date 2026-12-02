from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_session, require_teacher
from app.core.config import settings
from app.db.session import get_session
from app.models import Course, CourseMember, Presentation, Slide, StoredFile
from app.schemas.presentation import PresentationDetailOut, PresentationOut
from app.security.sessions import AuthenticatedSession
from app.services import presentation_renderer, presentation_service
from app.services.presentation_parser import PPTX_MIME, PresentationParseError
from app.services.presentation_service import PresentationError

router = APIRouter(tags=["presentations"])


async def _course(db: AsyncSession, course_id: str, school_id: str) -> Course:
    course = await db.get(Course, course_id)
    if (
        course is None
        or course.deleted_at is not None
        or course.school_id != school_id
    ):
        raise HTTPException(status_code=404, detail="课程不存在")
    return course


async def _authorize_course_read(
    db: AsyncSession, course: Course, ctx: AuthenticatedSession
) -> None:
    user = ctx.user
    if user.role == "platform_admin":
        raise HTTPException(status_code=403, detail="管理员不能浏览课程内容")
    if user.role == "teacher":
        if course.teacher_id != user.id:
            raise HTTPException(status_code=403, detail="只能查看自己负责的课程课件")
        return
    membership = (
        await db.execute(
            select(CourseMember.id).where(
                CourseMember.course_id == course.id,
                CourseMember.user_id == user.id,
                CourseMember.left_at.is_(None),
            )
        )
    ).first()
    if membership is None:
        raise HTTPException(status_code=404, detail="课程不存在")


async def _owned_course(
    db: AsyncSession, course_id: str, ctx: AuthenticatedSession
) -> Course:
    course = await _course(db, course_id, ctx.user.school_id)
    if course.teacher_id != ctx.user.id:
        raise HTTPException(status_code=403, detail="只能管理自己负责的课程课件")
    return course


async def _presentation(
    db: AsyncSession, presentation_id: str, school_id: str
) -> Presentation:
    record = await db.get(Presentation, presentation_id)
    if (
        record is None
        or record.deleted_at is not None
        or record.school_id != school_id
    ):
        raise HTTPException(status_code=404, detail="课件不存在")
    return record


async def _readable_presentation(
    db: AsyncSession, presentation_id: str, ctx: AuthenticatedSession
) -> Presentation:
    record = await _presentation(db, presentation_id, ctx.user.school_id)
    course = await _course(db, record.course_id, ctx.user.school_id)
    await _authorize_course_read(db, course, ctx)
    return record


async def _owned_presentation(
    db: AsyncSession, presentation_id: str, ctx: AuthenticatedSession
) -> Presentation:
    record = await _presentation(db, presentation_id, ctx.user.school_id)
    await _owned_course(db, record.course_id, ctx)
    return record


async def _read_upload(file: UploadFile) -> bytes:
    if file.content_type not in {None, "", PPTX_MIME, "application/octet-stream"}:
        raise HTTPException(status_code=422, detail="文件类型必须是 PPTX")
    content = await file.read(settings.presentation_max_upload_bytes + 1)
    if len(content) > settings.presentation_max_upload_bytes:
        raise HTTPException(status_code=413, detail="文件超过 100 MB 上限")
    return content


@router.get(
    "/courses/{course_id}/presentations", response_model=list[PresentationOut]
)
async def list_presentations(
    course_id: str,
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> list[PresentationOut]:
    course = await _course(db, course_id, ctx.user.school_id)
    await _authorize_course_read(db, course, ctx)
    rows = (
        await db.execute(
            select(Presentation, StoredFile)
            .join(StoredFile, Presentation.file_id == StoredFile.id)
            .where(
                Presentation.course_id == course.id,
                Presentation.deleted_at.is_(None),
            )
            .order_by(Presentation.created_at.desc())
        )
    ).all()
    return [presentation_service.presentation_out(record, file) for record, file in rows]


@router.post(
    "/courses/{course_id}/presentations",
    response_model=PresentationOut,
    status_code=status.HTTP_201_CREATED,
)
async def upload_presentation(
    course_id: str,
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    ctx: AuthenticatedSession = Depends(require_teacher),
    db: AsyncSession = Depends(get_session),
) -> PresentationOut:
    course = await _owned_course(db, course_id, ctx)
    try:
        record = await presentation_service.create_presentation(
            db,
            course=course,
            user=ctx.user,
            filename=file.filename or "presentation.pptx",
            content=await _read_upload(file),
            title=title,
        )
        stored = await db.get(StoredFile, record.file_id)
        if stored is None:
            raise PresentationError("课件原件记录不存在")
        return presentation_service.presentation_out(record, stored)
    except PresentationParseError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except PresentationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get(
    "/presentations/{presentation_id}", response_model=PresentationDetailOut
)
async def get_presentation(
    presentation_id: str,
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> PresentationDetailOut:
    record = await _readable_presentation(db, presentation_id, ctx)
    try:
        return await presentation_service.presentation_detail(db, record)
    except PresentationError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post(
    "/presentations/{presentation_id}/render", response_model=PresentationDetailOut
)
async def render_presentation(
    presentation_id: str,
    ctx: AuthenticatedSession = Depends(require_teacher),
    db: AsyncSession = Depends(get_session),
) -> PresentationDetailOut:
    record = await _owned_presentation(db, presentation_id, ctx)
    try:
        await presentation_renderer.render_presentation(db, record)
    except presentation_renderer.RenderError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return await presentation_service.presentation_detail(db, record)


@router.post(
    "/presentations/{presentation_id}/replace", response_model=PresentationOut
)
async def replace_presentation(
    presentation_id: str,
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    ctx: AuthenticatedSession = Depends(require_teacher),
    db: AsyncSession = Depends(get_session),
) -> PresentationOut:
    previous = await _owned_presentation(db, presentation_id, ctx)
    course = await _owned_course(db, previous.course_id, ctx)
    try:
        record = await presentation_service.create_presentation(
            db,
            course=course,
            user=ctx.user,
            filename=file.filename or "presentation.pptx",
            content=await _read_upload(file),
            title=title or previous.title,
            replaces=previous,
        )
        stored = await db.get(StoredFile, record.file_id)
        if stored is None:
            raise PresentationError("课件原件记录不存在")
        return presentation_service.presentation_out(record, stored)
    except PresentationParseError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except PresentationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/presentations/{presentation_id}")
async def delete_presentation(
    presentation_id: str,
    ctx: AuthenticatedSession = Depends(require_teacher),
    db: AsyncSession = Depends(get_session),
) -> dict:
    record = await _owned_presentation(db, presentation_id, ctx)
    try:
        await presentation_service.delete_presentation(db, record)
    except PresentationError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"id": presentation_id, "deleted": True, "original_retained": True}


@router.get("/presentations/{presentation_id}/download")
async def download_presentation(
    presentation_id: str,
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> FileResponse:
    record = await _readable_presentation(db, presentation_id, ctx)
    stored = await db.get(StoredFile, record.file_id)
    if stored is None or stored.deleted_at is not None:
        raise HTTPException(status_code=404, detail="课件原件不存在")
    try:
        path = presentation_service.resolve_storage_path(stored.storage_key)
    except PresentationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not path.is_file():
        raise HTTPException(status_code=404, detail="课件原件文件已丢失")
    return FileResponse(
        path=path, media_type=stored.mime, filename=stored.original_name
    )


@router.get("/presentations/{presentation_id}/slides/{slide_index}/image")
async def slide_image(
    presentation_id: str,
    slide_index: int,
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> FileResponse:
    await _readable_presentation(db, presentation_id, ctx)
    slide = (
        await db.execute(
            select(Slide).where(
                Slide.presentation_id == presentation_id,
                Slide.slide_index == slide_index,
            )
        )
    ).scalar_one_or_none()
    if slide is None:
        raise HTTPException(status_code=404, detail="页面不存在")
    if not slide.image_key or slide.image_status != "ready":
        raise HTTPException(status_code=409, detail="页面图片尚未渲染完成")
    try:
        path = presentation_service.resolve_storage_path(slide.image_key)
    except PresentationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not path.is_file():
        raise HTTPException(status_code=404, detail="页面图片文件已丢失")
    return FileResponse(path=path, media_type="image/png")


@router.get(
    "/presentations/{presentation_id}/slides/{slide_index}/assets/{asset_index}"
)
async def slide_asset(
    presentation_id: str,
    slide_index: int,
    asset_index: int,
    ctx: AuthenticatedSession = Depends(get_current_session),
    db: AsyncSession = Depends(get_session),
) -> FileResponse:
    await _readable_presentation(db, presentation_id, ctx)
    slide = (
        await db.execute(
            select(Slide).where(
                Slide.presentation_id == presentation_id,
                Slide.slide_index == slide_index,
            )
        )
    ).scalar_one_or_none()
    if slide is None:
        raise HTTPException(status_code=404, detail="页面不存在")
    block = next(
        (
            item
            for item in slide.blocks or []
            if item.get("type") == "image"
            and item.get("asset_index") == asset_index
        ),
        None,
    )
    if block is None or not block.get("asset_key"):
        raise HTTPException(status_code=404, detail="图片资源不存在")
    try:
        path = presentation_service.resolve_storage_path(str(block["asset_key"]))
    except PresentationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not path.is_file():
        raise HTTPException(status_code=404, detail="图片资源文件已丢失")
    return FileResponse(
        path=path, media_type=str(block.get("content_type") or "application/octet-stream")
    )
