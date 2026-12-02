from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class RenderJobOut(BaseModel):
    id: str
    status: str
    attempt: int
    error_code: str | None = None
    error_message: str | None = None
    page_count: int | None = None
    output_bytes: int | None = None
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None


class PresentationOut(BaseModel):
    id: str
    course_id: str
    file_id: str
    title: str
    original_name: str
    size_bytes: int
    version: int
    slide_count: int
    status: str
    render_status: str
    render_error: str | None = None
    parse_warnings: list[Any] = Field(default_factory=list)
    replaced_by_id: str | None = None
    uploaded_by: str
    created_at: datetime
    updated_at: datetime


class SlideOut(BaseModel):
    id: str
    slide_index: int
    title: str | None = None
    text_content: str | None = None
    notes: str | None = None
    blocks: list[dict[str, Any]] = Field(default_factory=list)
    image_status: str
    width: int | None = None
    height: int | None = None
    parse_warnings: list[Any] = Field(default_factory=list)
    image_url: str
    created_at: datetime


class PresentationDetailOut(PresentationOut):
    slides: list[SlideOut]
    latest_render_job: RenderJobOut | None = None
