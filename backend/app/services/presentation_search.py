"""课件跨页检索：基于 Slide 文本的关键词/BM25 Top-N。

为课堂讨论提供“当前页之外、与问题相关的课件页”，命中页可被引用为 [pN]。
仅依赖纯 Python 词法函数（_keyword_tokens/_idf/_bm25/_snippet），不启用向量库。
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Slide
from app.tools.builtin.knowledge_retrieval import (
    _bm25,
    _idf,
    _keyword_tokens,
    _snippet,
)


@dataclass(slots=True)
class SlideHit:
    slide_index: int
    title: str | None
    excerpt: str
    label: str
    score: float


def _slide_text(slide: Slide) -> str:
    parts: list[str] = []
    if slide.title:
        parts.append(slide.title)
    if slide.text_content:
        parts.append(slide.text_content)
    for block in slide.blocks or []:
        if isinstance(block, dict):
            text = block.get("text")
            if isinstance(text, str) and text.strip():
                parts.append(text)
    return "\n".join(parts)


async def search_slides(
    db: AsyncSession,
    presentation_id: str,
    query: str,
    *,
    current_slide_index: int | None = None,
    limit: int = 5,
) -> list[SlideHit]:
    """返回与 query 相关、但不包含 current_slide_index 的 Top-N 课件页。"""
    if not query or not query.strip():
        return []
    slides = list(
        (
            await db.execute(
                select(Slide)
                .where(Slide.presentation_id == presentation_id)
                .order_by(Slide.slide_index)
            )
        )
        .scalars()
        .all()
    )
    if not slides:
        return []

    query_tokens = _keyword_tokens(query)
    if not query_tokens:
        return []

    docs: list[list[str]] = []
    indexed: list[tuple[Slide, str, list[str]]] = []
    for slide in slides:
        text = _slide_text(slide)
        tokens = _keyword_tokens(text)
        if not tokens:
            continue
        docs.append(tokens)
        indexed.append((slide, text, tokens))
    if not indexed:
        return []

    idf = _idf(docs)
    avgdl = sum(len(d) for d in docs) / len(docs)

    scored: list[tuple[float, Slide, str]] = []
    for slide, text, tokens in indexed:
        score = _bm25(query_tokens, tokens, idf, avgdl)
        if score <= 0:
            continue
        scored.append((score, slide, text))
    scored.sort(key=lambda item: (-item[0], item[1].slide_index))

    results: list[SlideHit] = []
    for score, slide, text in scored:
        if current_slide_index is not None and slide.slide_index == current_slide_index:
            continue
        results.append(
            SlideHit(
                slide_index=slide.slide_index,
                title=slide.title,
                excerpt=_snippet(text, query),
                label=f"[p{slide.slide_index}]",
                score=round(score, 4),
            )
        )
        if len(results) >= limit:
            break
    return results
