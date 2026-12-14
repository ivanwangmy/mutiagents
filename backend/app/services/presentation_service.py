from __future__ import annotations

import asyncio
import hashlib
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import (
    ClassroomSession,
    Course,
    Presentation,
    RenderJob,
    Slide,
    StoredFile,
    User,
)
from app.schemas.presentation import (
    PresentationDetailOut,
    PresentationOut,
    RenderJobOut,
    SlideOut,
)
from app.security.timeutil import utcnow
from app.services.presentation_parser import PPTX_MIME, ParsedPresentation, parse_pptx


class PresentationError(Exception):
    pass


def safe_original_name(filename: str) -> str:
    return filename.replace("\\", "/").rsplit("/", 1)[-1].strip() or "presentation.pptx"


def resolve_storage_path(storage_key: str, *, root: Path | None = None) -> Path:
    base = (root or settings.upload_root_path).resolve()
    path = (base / storage_key).resolve()
    if not path.is_relative_to(base):
        raise PresentationError("文件路径非法")
    return path


def presentation_out(record: Presentation, file: StoredFile) -> PresentationOut:
    return PresentationOut(
        id=record.id,
        course_id=record.course_id,
        file_id=record.file_id,
        title=record.title,
        original_name=file.original_name,
        size_bytes=file.size_bytes,
        version=record.version,
        slide_count=record.slide_count,
        status=record.status,
        render_status=record.render_status,
        render_error=record.render_error,
        parse_warnings=record.parse_warnings or [],
        replaced_by_id=record.replaced_by_id,
        uploaded_by=record.uploaded_by,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


async def presentation_detail(
    db: AsyncSession, record: Presentation
) -> PresentationDetailOut:
    file = await db.get(StoredFile, record.file_id)
    if file is None:
        raise PresentationError("课件原件记录不存在")
    slides = list(
        (
            await db.execute(
                select(Slide)
                .where(Slide.presentation_id == record.id)
                .order_by(Slide.slide_index)
            )
        )
        .scalars()
        .all()
    )
    latest_job = (
        await db.execute(
            select(RenderJob)
            .where(RenderJob.presentation_id == record.id)
            .order_by(RenderJob.created_at.desc(), RenderJob.attempt.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    base = presentation_out(record, file)
    return PresentationDetailOut(
        **base.model_dump(),
        slides=[
            SlideOut(
                id=slide.id,
                slide_index=slide.slide_index,
                title=slide.title,
                text_content=slide.text_content,
                notes=slide.notes,
                blocks=slide.blocks or [],
                image_status=slide.image_status,
                width=slide.width,
                height=slide.height,
                parse_warnings=slide.parse_warnings or [],
                image_url=(
                    f"/api/presentations/{record.id}/slides/{slide.slide_index}/image"
                ),
                created_at=slide.created_at,
            )
            for slide in slides
        ],
        latest_render_job=(
            RenderJobOut.model_validate(latest_job, from_attributes=True)
            if latest_job
            else None
        ),
    )


def _write_asset(root: Path, storage_key: str, content: bytes) -> None:
    path = resolve_storage_path(storage_key, root=root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def _store_assets(parsed: ParsedPresentation, presentation_id: str) -> None:
    root = settings.upload_root_path
    for parsed_slide in parsed.slides:
        for asset in parsed_slide.assets:
            key = (
                f"presentations/assets/{presentation_id}/"
                f"{parsed_slide.slide_index:04d}/{asset.asset_index:03d}.{asset.extension}"
            )
            _write_asset(root, key, asset.content)
            for block in parsed_slide.blocks:
                if (
                    block.get("type") == "image"
                    and block.get("asset_index") == asset.asset_index
                ):
                    block["asset_key"] = key
                    block["asset_url"] = (
                        f"/api/presentations/{presentation_id}/slides/"
                        f"{parsed_slide.slide_index}/assets/{asset.asset_index}"
                    )
                    break


async def create_presentation(
    db: AsyncSession,
    *,
    course: Course,
    user: User,
    filename: str,
    content: bytes,
    title: str | None,
    replaces: Presentation | None = None,
) -> Presentation:
    safe_name = safe_original_name(filename)
    if Path(safe_name).suffix.lower() != ".pptx":
        raise PresentationError("仅支持 .pptx 文件")
    if not content:
        raise PresentationError("不能上传空文件")
    if len(content) > settings.presentation_max_upload_bytes:
        raise PresentationError("文件超过 100 MB 上限")

    parsed = await asyncio.to_thread(
        parse_pptx,
        content,
        max_slides=settings.presentation_max_slides,
        max_uncompressed_bytes=settings.presentation_max_uncompressed_bytes,
    )
    storage_key = (
        f"presentations/{course.school_id}/{course.id}/{uuid.uuid4().hex}.pptx"
    )
    await asyncio.to_thread(_write_asset, settings.upload_root_path, storage_key, content)
    file = StoredFile(
        school_id=course.school_id,
        course_id=course.id,
        owner_id=user.id,
        purpose="presentation",
        original_name=safe_name[:255],
        storage_backend="local",
        storage_key=storage_key,
        mime=PPTX_MIME,
        size_bytes=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        status="ready",
    )
    db.add(file)
    await db.flush()
    record = Presentation(
        school_id=course.school_id,
        course_id=course.id,
        file_id=file.id,
        title=((title or "").strip() or Path(safe_name).stem)[:200],
        version=(replaces.version + 1) if replaces else 1,
        slide_count=len(parsed.slides),
        status="ready",
        render_status="pending",
        parse_warnings=parsed.warnings,
        uploaded_by=user.id,
    )
    db.add(record)
    await db.flush()
    await asyncio.to_thread(_store_assets, parsed, record.id)
    for item in parsed.slides:
        db.add(
            Slide(
                presentation_id=record.id,
                slide_index=item.slide_index,
                title=item.title,
                text_content=item.text_content,
                notes=item.notes,
                blocks=item.blocks,
                image_status="pending",
                width=item.width,
                height=item.height,
                parse_warnings=item.parse_warnings,
            )
        )
    if replaces is not None:
        now = utcnow()
        replaces.replaced_by_id = record.id
        replaces.deleted_at = now
        old_file = await db.get(StoredFile, replaces.file_id)
        if old_file is not None:
            old_file.deleted_at = now
    await db.commit()
    await db.refresh(record)
    await db.refresh(file)
    return record


async def delete_presentation(db: AsyncSession, record: Presentation) -> None:
    # 真实课堂状态为 active（非 live）；进行中的课堂占用课件时禁止软删。
    live = (
        await db.execute(
            select(ClassroomSession.id).where(
                ClassroomSession.presentation_id == record.id,
                ClassroomSession.status == "active",
                ClassroomSession.deleted_at.is_(None),
            )
        )
    ).first()
    if live is not None:
        raise PresentationError("该课件正在被进行中的课堂使用，不能删除")
    now = utcnow()
    record.deleted_at = now
    file = await db.get(StoredFile, record.file_id)
    if file is not None:
        file.deleted_at = now
    await db.commit()
