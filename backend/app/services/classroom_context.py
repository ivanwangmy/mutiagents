"""课堂上下文装配：把“当前页 + 跨页检索命中 + 引用规则”渲染为提示词块。

上下文来源由课堂翻页方式决定：

- ``synchronized``：使用教师控制的课堂共享页（context_scope = classroom）；
- ``independent``：学生提问时使用该学生自己的阅读页（context_scope = student），
  教师提问仍使用共享页；学生尚未设置个人页时回落到教师当前页并标注。

该上下文在会话内每次发消息时快照一次，随讨论任务持久化到
``task_executions.classroom_context``，并用于：
1. 注入 executor / DiscussionRunner 的系统提示；
2. 校验 Agent 发言中的 [pK] 引用是否落在快照页集合内。
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ClassroomParticipant, ClassroomSession, Presentation, Slide
from app.security.timeutil import utcnow
from app.services.presentation_search import SlideHit, search_slides

MAX_CURRENT_TEXT = 1200
MAX_ELEMENTS_TEXT = 600
MAX_NOTES_TEXT = 300


@dataclass(slots=True)
class ClassroomContext:
    session_id: str
    course_id: str
    presentation_id: str
    current_slide_index: int
    current_slide: dict | None
    retrieval: list[dict] = field(default_factory=list)
    available_pages: list[int] = field(default_factory=list)
    snapshot_at: str = ""
    navigation_mode: str = "synchronized"
    context_scope: str = "classroom"
    viewer_user_id: str | None = None
    presentation_title: str = ""
    presentation_version: int = 1
    total_slides: int = 0
    page_context_version: str = ""

    def to_dict(self) -> dict:
        return {
            "session_id": self.session_id,
            "course_id": self.course_id,
            "presentation_id": self.presentation_id,
            "current_slide_index": self.current_slide_index,
            "current_slide": self.current_slide,
            "retrieval": self.retrieval,
            "available_pages": list(self.available_pages),
            "snapshot_at": self.snapshot_at,
            "navigation_mode": self.navigation_mode,
            "context_scope": self.context_scope,
            "viewer_user_id": self.viewer_user_id,
            "presentation_title": self.presentation_title,
            "presentation_version": self.presentation_version,
            "total_slides": self.total_slides,
            "page_context_version": self.page_context_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ClassroomContext":
        return cls(
            session_id=str(data.get("session_id") or ""),
            course_id=str(data.get("course_id") or ""),
            presentation_id=str(data.get("presentation_id") or ""),
            current_slide_index=int(data.get("current_slide_index") or 1),
            current_slide=data.get("current_slide"),
            retrieval=list(data.get("retrieval") or []),
            available_pages=[int(item) for item in data.get("available_pages") or []],
            snapshot_at=str(data.get("snapshot_at") or ""),
            navigation_mode=str(data.get("navigation_mode") or "synchronized"),
            context_scope=str(data.get("context_scope") or "classroom"),
            viewer_user_id=data.get("viewer_user_id"),
            presentation_title=str(data.get("presentation_title") or ""),
            presentation_version=int(data.get("presentation_version") or 1),
            total_slides=int(data.get("total_slides") or 0),
            page_context_version=str(data.get("page_context_version") or ""),
        )


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "…"


_TEXT_KEYS = {"text", "content", "title", "cell", "cells", "rows", "value"}


def _collect_block_text(value, out: list[str], depth: int = 0) -> None:
    if depth > 4 or len(" ".join(out)) > MAX_ELEMENTS_TEXT:
        return
    if isinstance(value, str):
        if value.strip():
            out.append(value.strip())
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if key in _TEXT_KEYS:
                _collect_block_text(item, out, depth + 1)
        return
    if isinstance(value, (list, tuple)):
        for item in value:
            _collect_block_text(item, out, depth + 1)


def _elements_text(blocks) -> str:
    if not blocks:
        return ""
    out: list[str] = []
    _collect_block_text(blocks, out)
    return _truncate(" | ".join(out), MAX_ELEMENTS_TEXT)


def _slide_dict(slide: Slide | None) -> dict | None:
    if slide is None:
        return None
    text = (slide.text_content or "").strip()
    return {
        "slide_index": slide.slide_index,
        "title": slide.title,
        "text": _truncate(text, MAX_CURRENT_TEXT) if text else "",
        "elements": _elements_text(slide.blocks),
        "notes": _truncate((slide.notes or "").strip(), MAX_NOTES_TEXT),
        "parse_limited": bool(slide.parse_warnings),
    }


def _hit_dict(hit: SlideHit) -> dict:
    return {
        "slide_index": hit.slide_index,
        "title": hit.title,
        "excerpt": hit.excerpt,
        "label": hit.label,
        "score": hit.score,
    }


def _context_version(presentation_id: str, version: int, slide_index: int) -> str:
    raw = f"{presentation_id}:{version}:{slide_index}".encode()
    return hashlib.sha1(raw).hexdigest()[:12]


async def build_classroom_context(
    db: AsyncSession,
    session_id: str,
    question: str,
    viewer_user_id: str | None = None,
) -> ClassroomContext | None:
    session = await db.get(ClassroomSession, session_id)
    if session is None:
        return None

    presentation = await db.get(Presentation, session.presentation_id)
    total_slides = presentation.slide_count if presentation else 0
    presentation_version = presentation.version if presentation else 1

    page_index = int(session.current_slide_index)
    scope = "classroom"
    if session.navigation_mode == "independent" and viewer_user_id:
        participant = (
            await db.execute(
                select(ClassroomParticipant).where(
                    ClassroomParticipant.classroom_session_id == session.id,
                    ClassroomParticipant.user_id == viewer_user_id,
                    ClassroomParticipant.role == "student",
                    ClassroomParticipant.left_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if participant is not None and participant.current_slide_index:
            page_index = int(participant.current_slide_index)
            scope = "student"

    current = (
        await db.execute(
            select(Slide).where(
                Slide.presentation_id == session.presentation_id,
                Slide.slide_index == page_index,
            )
        )
    ).scalar_one_or_none()

    hits = await search_slides(
        db,
        session.presentation_id,
        question,
        current_slide_index=page_index,
        limit=5,
    )
    retrieval = [_hit_dict(h) for h in hits]
    available = {page_index}
    available.update(int(h.slide_index) for h in hits)

    return ClassroomContext(
        session_id=session.id,
        course_id=session.course_id,
        presentation_id=session.presentation_id,
        current_slide_index=page_index,
        current_slide=_slide_dict(current),
        retrieval=retrieval,
        available_pages=sorted(available),
        snapshot_at=utcnow().isoformat(),
        navigation_mode=session.navigation_mode,
        context_scope=scope,
        viewer_user_id=viewer_user_id,
        presentation_title=presentation.title if presentation else "",
        presentation_version=presentation_version,
        total_slides=int(total_slides or 0),
        page_context_version=_context_version(
            session.presentation_id, presentation_version, page_index
        ),
    )


def render_context_block(ctx: ClassroomContext) -> str:
    scope_label = "学生个人阅读页" if ctx.context_scope == "student" else "课堂共享页"
    mode_label = "自由翻页" if ctx.navigation_mode == "independent" else "实时同步"
    lines: list[str] = ["【课堂课件上下文】"]
    lines.append(
        f"来源：{scope_label}（{mode_label}模式）；课件：{ctx.presentation_title}"
        f"（v{ctx.presentation_version}，共 {ctx.total_slides} 页）"
    )
    lines.append(f"当前页：第 {ctx.current_slide_index} 页")
    slide = ctx.current_slide or {}
    if slide.get("title"):
        lines.append(f"当前页标题：{slide['title']}")
    if slide.get("text"):
        lines.append(f"当前页正文：{slide['text']}")
    else:
        lines.append("当前页正文：（无文本内容）")
    if slide.get("elements"):
        lines.append(f"当前页结构化内容：{slide['elements']}")
    if slide.get("notes"):
        lines.append(f"当前页备注：{slide['notes']}")
    if slide.get("parse_limited"):
        lines.append(
            "解析限制：当前页部分视觉元素无法被系统解析，请仅依据可获取的文本回答，不要猜测缺失内容。"
        )
    lines.append("")
    lines.append("相关课件页：")
    if ctx.retrieval:
        for hit in ctx.retrieval:
            title = hit.get("title") or "（无标题）"
            excerpt = hit.get("excerpt") or ""
            lines.append(f"- {hit['label']} {title} — {excerpt}")
    else:
        lines.append("（无）")
    lines.append("")
    pages = "、".join(f"p{n}" for n in ctx.available_pages)
    lines.append("使用规则：")
    lines.append(f"- 可引用的课件页码仅限：{pages}（其中当前页为 p{ctx.current_slide_index}）。")
    lines.append("- 引用格式为 [pK]，K 为页码，例如 [p3]。")
    lines.append("- 严禁引用未在上述列表中出现的页码；违反者该发言将被拒绝发布。")
    lines.append("- 优先结合当前页内容回答课件相关问题；若当前页没有相关内容，应如实说明。")
    lines.append(
        "- 不要因为用户提到某个知识点就假设当前页包含该内容；请区分课件原文、知识补充与推理分析。"
    )
    lines.append(
        "- 若使用相关课件页或其他页面内容，必须明确说明来源页码；不要把旧页面当作当前页。"
    )
    return "\n".join(lines)
