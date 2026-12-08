"""统一专业知识检索：权限过滤、关键词/全文与可降级的语义相似度。"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Course,
    CourseMember,
    CurriculumCourse,
    CurriculumVersion,
    KnowledgeChapter,
    KnowledgeChunk,
    KnowledgeLink,
    KnowledgePoint,
    KnowledgeSource,
    StoredFile,
    User,
)
from app.tools.builtin.knowledge_retrieval import (
    _bm25,
    _cosine,
    _idf,
    _keyword_tokens,
    _semantic_tokens,
    _snippet,
)


CANDIDATE_LIMIT = 3000
QUESTION_NOISE = re.compile(
    r"(?:请问|请介绍|请讲解|什么是|是什么|如何|为什么|怎么|哪些|一下|告诉我|解释)"
)


class KnowledgeSearchError(ValueError):
    def __init__(self, message: str, *, kind: str = "validation") -> None:
        super().__init__(message)
        self.kind = kind


@dataclass(slots=True)
class SearchScope:
    user: User
    course_ids: set[str]
    is_admin: bool


async def build_search_scope(db: AsyncSession, user: User) -> SearchScope:
    if user.role == "platform_admin":
        return SearchScope(user=user, course_ids=set(), is_admin=True)
    if user.role == "teacher":
        ids = set(
            (
                await db.execute(
                    select(Course.id).where(
                        Course.teacher_id == user.id, Course.deleted_at.is_(None)
                    )
                )
            )
            .scalars()
            .all()
        )
    else:
        ids = set(
            (
                await db.execute(
                    select(CourseMember.course_id).where(
                        CourseMember.user_id == user.id,
                        CourseMember.left_at.is_(None),
                    )
                )
            )
            .scalars()
            .all()
        )
    return SearchScope(user=user, course_ids=set(ids), is_admin=False)


def _source_conditions(scope: SearchScope, review_status: str | None):
    conditions = [
        KnowledgeSource.school_id == scope.user.school_id,
        KnowledgeSource.deleted_at.is_(None),
    ]
    if scope.is_admin:
        conditions.append(
            KnowledgeSource.review_status == (review_status or "approved")
        )
        return conditions

    conditions.append(KnowledgeSource.review_status == "approved")
    curriculum_visible = and_(
        KnowledgeSource.source_type == "curriculum",
        CurriculumVersion.status == "published",
        CurriculumVersion.deleted_at.is_(None),
    )
    if scope.user.role == "student":
        if not scope.user.major_id:
            curriculum_visible = and_(curriculum_visible, False)
        else:
            curriculum_visible = and_(
                curriculum_visible,
                KnowledgeSource.major_id == scope.user.major_id,
            )
    visible = [curriculum_visible]
    if scope.course_ids:
        visible.append(KnowledgeSource.course_id.in_(scope.course_ids))
        # 已加入课程本身也是课程知识授权依据，即使用户资料未填写专业。
        visible.append(
            and_(
                KnowledgeSource.source_type == "curriculum",
                CurriculumVersion.status == "published",
                CurriculumVersion.deleted_at.is_(None),
                KnowledgePoint.curriculum_course_id.in_(
                    select(Course.curriculum_course_id).where(
                        Course.id.in_(scope.course_ids),
                        Course.curriculum_course_id.is_not(None),
                    )
                ),
            )
        )
    conditions.append(or_(*visible))
    return conditions


def _base_conditions(scope: SearchScope, review_status: str | None):
    return [
        or_(
            KnowledgeChunk.knowledge_point_id.is_(None),
            KnowledgePoint.status == "approved",
        ),
        *_source_conditions(scope, review_status),
    ]


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _query_phrases(query: str) -> list[str]:
    values = [query.strip()]
    values.extend(
        item.strip()
        for item in re.split(r"[\s,，。；;？?！!]+", QUESTION_NOISE.sub(" ", query))
    )
    values.extend(re.findall(r"[A-Za-z0-9][A-Za-z0-9_.+\-]+", query))
    result = []
    for value in values:
        if len(value) >= 2 and value not in result:
            result.append(value)
    return result[:6]


def _lexical_condition(query: str, postgresql: bool):
    phrases = _query_phrases(query)
    matches = [
        KnowledgeChunk.content.ilike(f"%{_escape_like(phrase)}%", escape="\\")
        for phrase in phrases
    ]
    if postgresql:
        matches.append(
            func.to_tsvector("simple", KnowledgeChunk.content).op("@@")(
                func.websearch_to_tsquery("simple", query)
            )
        )
    return or_(*matches) if matches else None


def _empty_result(
    query: str, mode: str, sort: str, postgresql: bool, message: str,
    *, status: str = "no_match", coverage: dict[str, int] | None = None,
    candidates: int = 0, truncated: bool = False,
) -> dict[str, Any]:
    return {
        "query": query,
        "mode": mode,
        "sort": sort,
        "count": 0,
        "no_results": True,
        "unknown": True,
        "retrieval_status": status,
        "coverage": coverage,
        "message": message,
        "retrieval": _retrieval_meta(mode, postgresql, candidates, truncated),
        "results": [],
    }


def _retrieval_meta(
    mode: str, postgresql: bool, candidates: int, truncated: bool
) -> dict[str, Any]:
    return {
        "keyword_backend": (
            "postgresql_full_text+ilike+python_bm25"
            if postgresql
            else "ilike+python_bm25_fallback"
        ),
        "semantic_backend": (
            "tfidf_char_ngram" if mode in {"semantic", "hybrid"} else None
        ),
        "full_text_available": postgresql,
        "pgvector_enabled": False,
        "semantic_degraded": mode in {"semantic", "hybrid"},
        "semantic_notice": (
            "语义检索使用字符 n-gram TF-IDF 余弦相似度，不使用神经嵌入模型；"
            "同义表达的召回能力有限。"
            if mode in {"semantic", "hybrid"}
            else None
        ),
        "fallback_reason": (
            None
            if postgresql
            else "当前数据库不是 PostgreSQL，全文检索已降级为 LIKE 候选筛选与 Python BM25。"
        ),
        "candidate_count": candidates,
        "candidates_truncated": truncated,
    }


async def _related_points(
    db: AsyncSession,
    scope: SearchScope,
    point_id: str,
    base_course_name: str | None,
) -> list[dict[str, Any]]:
    links = list(
        (
            (
                await db.execute(
                    select(KnowledgeLink).where(
                        KnowledgeLink.status == "approved",
                        or_(
                            KnowledgeLink.from_point_id == point_id,
                            KnowledgeLink.to_point_id == point_id,
                        ),
                    )
                )
            )
            .scalars()
            .all()
        )
    )
    other_ids = {
        link.to_point_id if link.from_point_id == point_id else link.from_point_id
        for link in links
    }
    if not other_ids:
        return []
    rows = (
        await db.execute(
            select(
                KnowledgePoint,
                KnowledgeSource,
                Course,
                CurriculumCourse,
            )
            .join(KnowledgeSource, KnowledgePoint.source_id == KnowledgeSource.id)
            .outerjoin(Course, KnowledgePoint.course_id == Course.id)
            .outerjoin(
                CurriculumCourse,
                KnowledgePoint.curriculum_course_id == CurriculumCourse.id,
            )
            .outerjoin(
                CurriculumVersion,
                KnowledgeSource.curriculum_version_id == CurriculumVersion.id,
            )
            .where(
                KnowledgePoint.id.in_(other_ids),
                KnowledgePoint.status == "approved",
                *_source_conditions(scope, "approved"),
            )
        )
    ).all()
    visible = {
        point.id: (point, course, curriculum_course)
        for point, _source, course, curriculum_course in rows
    }
    result = []
    for link in links:
        outgoing = link.from_point_id == point_id
        other_id = link.to_point_id if outgoing else link.from_point_id
        item = visible.get(other_id)
        if item is None or not link.evidence or not link.evidence.strip():
            continue
        point, course, curriculum_course = item
        course_name = (
            course.name
            if course is not None
            else curriculum_course.name if curriculum_course is not None else None
        )
        result.append(
            {
                "id": point.id,
                "name": point.name,
                "relation_type": link.relation_type,
                "direction": "outgoing" if outgoing else "incoming",
                "evidence": link.evidence,
                "course_id": point.course_id,
                "course_name": course_name,
                "cross_course": bool(
                    course_name and base_course_name and course_name != base_course_name
                ),
            }
        )
    return result[:20]


async def search_knowledge(
    db: AsyncSession,
    *,
    user: User,
    query: str,
    mode: str = "hybrid",
    top_k: int = 10,
    min_score: float = 0.12,
    sort: str = "relevance",
    school_id: str | None = None,
    major_id: str | None = None,
    course_id: str | None = None,
    source_id: str | None = None,
    source_type: str | None = None,
    review_status: str | None = None,
) -> dict[str, Any]:
    """供 API 与后续 Agent 共用的唯一专业知识检索入口。"""
    query = query.strip()
    if not query or len(query) > 300:
        raise KnowledgeSearchError("检索内容长度必须为 1–300 个字符")
    if mode not in {"keyword", "semantic", "hybrid"}:
        raise KnowledgeSearchError("检索模式必须是 keyword、semantic 或 hybrid")
    if sort not in {"relevance", "newest", "oldest", "course", "source"}:
        raise KnowledgeSearchError("不支持的排序方式")
    if not 1 <= top_k <= 20 or not 0 <= min_score <= 1:
        raise KnowledgeSearchError("top_k 必须为 1–20，min_score 必须为 0–1")
    scope = await build_search_scope(db, user)
    if school_id and school_id != user.school_id:
        raise KnowledgeSearchError("不能检索其他学校的专业知识", kind="permission")
    if not scope.is_admin and review_status not in {None, "approved"}:
        raise KnowledgeSearchError("只能检索已审核发布的专业知识", kind="permission")

    postgresql = db.bind.dialect.name == "postgresql" if db.bind else False
    query_keyword = _keyword_tokens(query)
    if not query_keyword:
        return _empty_result(
            query,
            mode,
            sort,
            postgresql,
            "检索词缺少有效关键词，未返回任何专业知识。",
        )

    conditions = _base_conditions(scope, review_status)
    if major_id:
        conditions.append(KnowledgeSource.major_id == major_id)
    if source_id:
        conditions.append(KnowledgeSource.id == source_id)
    if source_type:
        conditions.append(KnowledgeSource.source_type == source_type)
    if course_id:
        course = await db.get(Course, course_id)
        if course is None or course.school_id != user.school_id:
            return _empty_result(
                query, mode, sort, postgresql, "指定课程不在当前可检索范围内。", status="scope_unavailable"
            )
        if not scope.is_admin and course_id not in scope.course_ids:
            return _empty_result(
                query, mode, sort, postgresql, "指定课程不在当前可检索范围内。", status="access_denied"
            )
        if course.curriculum_course_id:
            conditions.append(
                or_(
                    KnowledgeSource.course_id == course_id,
                    and_(
                        KnowledgeSource.source_type == "curriculum",
                        KnowledgePoint.curriculum_course_id
                        == course.curriculum_course_id,
                    ),
                )
            )
        else:
            conditions.append(KnowledgeSource.course_id == course_id)
    scope_conditions = list(conditions)
    if mode == "keyword":
        lexical = _lexical_condition(query, postgresql)
        if lexical is not None:
            conditions.append(lexical)

    stmt = (
        select(
            KnowledgeChunk,
            KnowledgeSource,
            KnowledgeChapter,
            KnowledgePoint,
            Course,
            CurriculumCourse,
            StoredFile,
        )
        .join(KnowledgeSource, KnowledgeChunk.source_id == KnowledgeSource.id)
        .outerjoin(KnowledgeChapter, KnowledgeChunk.chapter_id == KnowledgeChapter.id)
        .outerjoin(
            KnowledgePoint, KnowledgeChunk.knowledge_point_id == KnowledgePoint.id
        )
        .outerjoin(Course, KnowledgeSource.course_id == Course.id)
        .outerjoin(
            CurriculumCourse,
            KnowledgePoint.curriculum_course_id == CurriculumCourse.id,
        )
        .outerjoin(
            CurriculumVersion,
            KnowledgeSource.curriculum_version_id == CurriculumVersion.id,
        )
        .outerjoin(StoredFile, KnowledgeSource.file_id == StoredFile.id)
    )
    counts = (await db.execute(
        stmt.with_only_columns(
            func.count(func.distinct(KnowledgeSource.id)),
            func.count(func.distinct(KnowledgeChunk.id)),
        ).where(*scope_conditions)
    )).one()
    scope_coverage = {"eligible_sources_with_chunks": counts[0], "eligible_chunks": counts[1]}
    rows = list((await db.execute(
        stmt.where(*conditions).order_by(KnowledgeChunk.created_at.desc()).limit(CANDIDATE_LIMIT + 1)
    )).all())
    truncated = len(rows) > CANDIDATE_LIMIT
    rows = rows[:CANDIDATE_LIMIT]
    if not rows:
        return _empty_result(
            query,
            mode,
            sort,
            postgresql,
            "未在当前权限范围内的已审核专业知识中找到相关内容；该内容应视为知识库未知，不能编造。",
            coverage=scope_coverage,
        )

    query_semantic = _semantic_tokens(query)
    keyword_documents = [_keyword_tokens(row[0].content) for row in rows]
    semantic_documents = [_semantic_tokens(row[0].content) for row in rows]
    keyword_idf = _idf(keyword_documents)
    semantic_idf = _idf(semantic_documents)
    avgdl = sum(len(item) for item in keyword_documents) / max(len(rows), 1)
    scored = []
    for row, keywords, semantics in zip(
        rows, keyword_documents, semantic_documents, strict=True
    ):
        # BM25/余弦在短文档上可能被“课程”等少量通用词放大；覆盖率过低时
        # 不返回结果，避免把知识库未知伪装成高相关命中。
        query_terms = set(query_semantic)
        coverage = len(query_terms & set(semantics)) / max(len(query_terms), 1)
        if coverage < 0.2:
            continue
        raw = _bm25(query_keyword, keywords, keyword_idf, avgdl)
        keyword_score = raw / (raw + 1.0) if raw > 0 else 0.0
        semantic_score = _cosine(query_semantic, semantics, semantic_idf)
        if mode == "keyword":
            score = keyword_score
        elif mode == "semantic":
            score = semantic_score
        else:
            score = 0.55 * keyword_score + 0.45 * semantic_score
        if score >= min_score and score > 0:
            scored.append((score, keyword_score, semantic_score, row))

    if sort == "relevance":
        scored.sort(key=lambda item: item[0], reverse=True)
    elif sort == "newest":
        scored.sort(key=lambda item: item[3][0].created_at, reverse=True)
    elif sort == "oldest":
        scored.sort(key=lambda item: item[3][0].created_at)
    elif sort == "source":
        scored.sort(key=lambda item: (item[3][1].title, -item[0]))
    else:
        scored.sort(
            key=lambda item: (
                (item[3][4].name if item[3][4] else "")
                or (item[3][5].name if item[3][5] else ""),
                -item[0],
            )
        )
    selected = scored[:top_k]
    results = []
    for score, keyword_score, semantic_score, row in selected:
        chunk, source, chapter, point, course, curriculum_course, stored_file = row
        course_name = (
            course.name
            if course is not None
            else curriculum_course.name if curriculum_course is not None else None
        )
        course_payload = (
            {
                "id": course.id if course else None,
                "curriculum_course_id": (
                    curriculum_course.id if curriculum_course else None
                ),
                "name": course_name,
                "term": course.term if course else None,
                "class_name": course.class_name if course else None,
            }
            if course is not None or curriculum_course is not None
            else None
        )
        related = (
            await _related_points(db, scope, point.id, course_name)
            if point is not None
            else []
        )
        results.append(
            {
                "chunk_id": chunk.id,
                "content": _snippet(chunk.content, query),
                "score": round(score, 4),
                "keyword_score": round(keyword_score, 4),
                "semantic_score": round(semantic_score, 4),
                "source": {
                    "id": source.id,
                    "title": source.title,
                    "source_type": source.source_type,
                    "source_version": source.source_version,
                    "review_status": source.review_status,
                    "file_id": source.file_id,
                    "original_name": (
                        stored_file.original_name if stored_file else None
                    ),
                },
                "course": course_payload,
                "chapter": (
                    {
                        "id": chapter.id,
                        "title": chapter.title,
                        "ordinal": chapter.ordinal,
                        "page_from": chapter.page_from,
                        "page_to": chapter.page_to,
                    }
                    if chapter
                    else None
                ),
                "location": {
                    "page": chunk.page,
                    "chunk_index": chunk.chunk_index,
                    "chapter_id": chunk.chapter_id,
                },
                "knowledge_point": (
                    {
                        "id": point.id,
                        "name": point.name,
                        "status": point.status,
                        "definition": point.definition,
                    }
                    if point
                    else None
                ),
                "related_points": related,
                "trust_status": (
                    "approved"
                    if source.review_status == "approved"
                    and (point is None or point.status == "approved")
                    else "pending_review"
                ),
            }
        )
    if not results:
        return _empty_result(
            query,
            mode,
            sort,
            postgresql,
            "未找到达到相关性阈值的已审核专业知识；该内容应视为知识库未知，不能编造。",
            coverage=scope_coverage,
            candidates=len(rows), truncated=truncated,
        )
    return {
        "query": query,
        "mode": mode,
        "sort": sort,
        "count": len(results),
        "no_results": False,
        "unknown": False,
        "retrieval_status": "hit",
        "coverage": scope_coverage,
        "message": "结果均来自当前权限范围内的知识来源，请结合来源与页码引用。",
        "retrieval": _retrieval_meta(mode, postgresql, len(rows), truncated),
        "results": results,
    }
