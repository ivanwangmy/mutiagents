from __future__ import annotations

import asyncio
import shutil
import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path

from PIL import Image
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import Presentation, RenderJob, Slide, StoredFile
from app.security.timeutil import utcnow
from app.services.presentation_service import resolve_storage_path


class RenderError(Exception):
    def __init__(self, message: str, code: str = "render_failed") -> None:
        super().__init__(message)
        self.code = code


@dataclass
class RenderedPage:
    slide_index: int
    image_key: str
    width: int
    height: int


_render_lock = asyncio.Lock()


def _run_container(work_dir: Path, container_name: str) -> None:
    command = [
        "docker",
        "run",
        "--rm",
        "--name",
        container_name,
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--user",
        "1000:1000",
        "--cpus",
        "2",
        "--memory",
        "2g",
        "--memory-swap",
        "2g",
        "--pids-limit",
        "128",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,size=268435456",
        "--mount",
        f"type=bind,source={work_dir.resolve()},target=/work",
        "--env",
        f"MAX_OUTPUT_BYTES={settings.presentation_render_output_max_bytes}",
        settings.presentation_render_image,
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=settings.presentation_render_timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        try:
            cleanup = subprocess.run(
                ["docker", "rm", "-f", container_name],
                capture_output=True,
                timeout=15,
                check=False,
            )
            removed = cleanup.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            removed = False
        message = (
            "LibreOffice 渲染超时，容器已终止"
            if removed
            else "LibreOffice 渲染超时，容器自动终止失败，请检查 Docker"
        )
        raise RenderError(message, code="timeout") from exc
    except FileNotFoundError as exc:
        raise RenderError("未找到 Docker 命令，无法启动渲染容器", code="renderer_unavailable") from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()[-800:]
        if result.returncode == 137 or "out of memory" in detail.lower():
            raise RenderError("渲染容器内存不足，任务已终止", code="oom")
        if result.returncode == 22:
            raise RenderError("渲染输出超过大小上限", code="invalid_output")
        message = "LibreOffice 渲染失败"
        if detail:
            message = f"{message}：{detail}"
        raise RenderError(message, code="render_failed")


def _validate_and_move_outputs(
    work_dir: Path, presentation: Presentation
) -> tuple[list[RenderedPage], int]:
    output_dir = work_dir / "output"
    expected = [
        output_dir / f"slide-{index}.png"
        for index in range(1, presentation.slide_count + 1)
    ]
    actual = list(output_dir.glob("*.png")) if output_dir.is_dir() else []
    if len(actual) != presentation.slide_count or any(
        not path.is_file() for path in expected
    ):
        raise RenderError(
            f"渲染页数不一致：应有 {presentation.slide_count} 页，实际 {len(actual)} 页",
            code="invalid_output",
        )
    output_bytes = sum(path.stat().st_size for path in expected)
    if output_bytes > settings.presentation_render_output_max_bytes:
        raise RenderError("渲染输出超过大小上限", code="invalid_output")

    dimensions: list[tuple[int, int]] = []
    for path in expected:
        try:
            with Image.open(path) as image:
                if image.format != "PNG":
                    raise RenderError("渲染输出不是有效 PNG", code="invalid_output")
                dimensions.append(image.size)
                image.verify()
        except RenderError:
            raise
        except Exception as exc:
            raise RenderError("渲染输出包含损坏图片", code="invalid_output") from exc

    destination_key = f"presentations/rendered/{presentation.id}"
    destination = resolve_storage_path(destination_key)
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True, exist_ok=True)
    pages: list[RenderedPage] = []
    try:
        for index, (source, size) in enumerate(zip(expected, dimensions, strict=True), start=1):
            key = f"{destination_key}/{index:04d}.png"
            target = resolve_storage_path(key)
            shutil.move(str(source), target)
            pages.append(
                RenderedPage(
                    slide_index=index,
                    image_key=key,
                    width=size[0],
                    height=size[1],
                )
            )
    except Exception:
        shutil.rmtree(destination, ignore_errors=True)
        raise
    return pages, output_bytes


def _prepare_work_dir(record: Presentation, stored: StoredFile, job_id: str) -> Path:
    root = settings.presentation_render_work_root_path.resolve()
    work_dir = (root / job_id).resolve()
    if not work_dir.is_relative_to(root):
        raise RenderError("渲染任务目录非法", code="invalid_output")
    if work_dir.exists():
        shutil.rmtree(work_dir)
    (work_dir / "input").mkdir(parents=True)
    (work_dir / "output").mkdir()
    source = resolve_storage_path(stored.storage_key)
    if not source.is_file():
        raise RenderError("课件原件文件已丢失", code="corrupt")
    shutil.copyfile(source, work_dir / "input" / "source.pptx")
    return work_dir


async def render_presentation(
    db: AsyncSession, record: Presentation
) -> RenderJob:
    if record.status != "ready" or not record.slide_count:
        raise RenderError("课件尚未成功解析，不能渲染", code="parse_error")
    stored = await db.get(StoredFile, record.file_id)
    if stored is None or stored.deleted_at is not None:
        raise RenderError("课件原件不存在", code="corrupt")
    attempt = int(
        (
            await db.execute(
                select(func.count(RenderJob.id)).where(
                    RenderJob.presentation_id == record.id
                )
            )
        ).scalar_one()
    ) + 1
    job_id = str(uuid.uuid4())
    job = RenderJob(
        id=job_id,
        school_id=record.school_id,
        course_id=record.course_id,
        presentation_id=record.id,
        file_id=record.file_id,
        status="queued",
        attempt=attempt,
        input_key=f"{job_id}/input/source.pptx",
        output_dir=f"{job_id}/output",
    )
    db.add(job)
    record.render_status = "pending"
    record.render_error = None
    await db.commit()

    work_dir = (settings.presentation_render_work_root_path / job_id).resolve()
    container_name = f"ai-classroom-render-{job_id}"
    async with _render_lock:
        job.status = "running"
        job.started_at = utcnow()
        record.render_status = "rendering"
        await db.commit()
        try:
            await asyncio.to_thread(_prepare_work_dir, record, stored, job_id)
            await asyncio.to_thread(_run_container, work_dir, container_name)
            pages, output_bytes = await asyncio.to_thread(
                _validate_and_move_outputs, work_dir, record
            )
            slides = list(
                (
                    await db.execute(
                        select(Slide).where(Slide.presentation_id == record.id)
                    )
                )
                .scalars()
                .all()
            )
            by_index = {slide.slide_index: slide for slide in slides}
            for page in pages:
                slide = by_index[page.slide_index]
                slide.image_key = page.image_key
                slide.image_status = "ready"
                slide.width = page.width
                slide.height = page.height
            job.status = "succeeded"
            job.page_count = len(pages)
            job.output_bytes = output_bytes
            record.render_status = "ready" if len(pages) == len(slides) else "partial"
        except RenderError as exc:
            job.status = "timeout" if exc.code == "timeout" else "failed"
            job.error_code = exc.code
            job.error_message = str(exc)
            record.render_status = "failed"
            record.render_error = str(exc)
        except Exception as exc:
            job.status = "failed"
            job.error_code = "render_failed"
            job.error_message = f"渲染任务失败：{type(exc).__name__}"
            record.render_status = "failed"
            record.render_error = "渲染任务发生内部错误，请查看服务日志"
        finally:
            job.finished_at = utcnow()
            if work_dir is not None:
                await asyncio.to_thread(shutil.rmtree, work_dir, True)
            await db.commit()
    await db.refresh(record)
    await db.refresh(job)
    return job
