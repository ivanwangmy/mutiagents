"""学习资源查询工具：按课程、主题或知识点定位可追溯的已审核学习资料。

三种模式：

- ``search``：自然语言主题检索，复用统一知识检索的权限与相关度过滤；
- ``knowledge_point``：按知识点返回来源片段、章节与页码；
- ``catalog``：列出某门课程下已审核的知识来源（教材、课程资料、培养方案）。

只返回当前用户权限内的已审核来源；没有资料时返回 ``unknown=true``，
不编造资源标题、章节或页码。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import and_, func, or_, select

from app.db.session import SessionLocal
from app.models import (
    Course,
    KnowledgeChapter,
    KnowledgeChunk,
    KnowledgePoint,
    KnowledgeSource,
    StoredFile,
)
from app.services import knowledge_graph_service
from app.services.knowledge_search import KnowledgeSearchError, search_knowledge
from app.services.mia_knowledge import current_conversation_id, resolve_current_user
from app.tools.base import ToolDefinition
from app.tools.builtin.knowledge_access import resolve_course

_NAME = "learning_resource_query"

_PARAMETERS: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "course_id": {
            "type": ["string", "null"],
            "description": "课程 ID；省略时使用当前对话绑定课程。catalog 模式必填或需绑定课程。",
        },
        "query": {
            "type": ["string", "null"],
            "minLength": 1,
            "maxLength": 300,
            "description": "自然语言主题，例如“需求价格弹性”。与 knowledge_point_id 二选一。",
        },
        "knowledge_point_id": {
            "type": ["string", "null"],
            "description": "已知知识点 ID；优先于 query。",
        },
        "resource_type": {
            "type": ["string", "null"],
            "enum": [None, "curriculum", "course_material", "textbook", "reference"],
            "description": "按来源类型过滤；省略表示全部类型。",
        },
        "limit": {
            "type": "integer",
            "minimum": 1,
            "maximum": 10,
            "default": 5,
            "description": "最多返回的资源条数。",
        },
    },
    "required": [],
}

_GUIDANCE = [
    "只返回当前权限范围内的已审核学习资源；没有资料时如实说明未知，不得编造标题、章节或页码。",
    "引用资源时必须保留来源标题、章节与页码，便于学习者回查。",
    "学生只能查看已加入课程与本人专业已发布培养方案内的资源；教师只能查看自己课程的资源。",
]

_DENIAL_MESSAGES = {
    "course_required": "catalog 模式需要课程上下文，请指定 course_id 或在课程对话中查询。",
    "course_not_found": "课程不存在或不属于当前学校。",
    "course_forbidden": "你无权查看该课程的学习资源。",
}


def _denied(message: str, reason: str) -> dict[str, Any]:
    return {
        "ok": False,
        "unknown": True,
        "reason": reason,
        "message": message,
        "guidance": _GUIDANCE,
    }


def _resource_from_hit(hit: dict[str, Any]) -> dict[str, Any]:
    source = hit.get("source") or {}
    chapter = hit.get("chapter") or {}
    location = hit.get("location") or {}
    point = hit.get("knowledge_point") or {}
    return {
        "source_id": source.get("id"),
        "title": source.get("title"),
        "source_type": source.get("source_type"),
        "source_version": source.get("source_version"),
        "file_name": source.get("original_name"),
        "chapter": chapter.get("title"),
        "page": location.get("page"),
        "chunk_index": location.get("chunk_index"),
        "snippet": hit.get("content"),
        "knowledge_point": point.get("name"),
        "course": (hit.get("course") or {}).get("name"),
        "trust_status": hit.get("trust_status"),
        "score": hit.get("score"),
    }


async def _search_resources(
    db,
    *,
    user,
    query: str,
    course_id: str | None,
    source_type: str | None,
    limit: int,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    data = await search_knowledge(
        db,
        user=user,
        query=query,
        mode="hybrid",
        top_k=min(20, limit * 2),
        course_id=course_id,
        source_type=source_type,
    )
    resources: list[dict[str, Any]] = []
    seen: set[tuple[Any, Any, Any]] = set()
    for hit in data.get("results") or []:
        source = hit.get("source") or {}
        location = hit.get("location") or {}
        key = (source.get("id"), location.get("page"), location.get("chunk_index"))
        if key in seen:
            continue
        seen.add(key)
        resources.append(_resource_from_hit(hit))
        if len(resources) >= limit:
            break
    return resources, data


async def _point_resources(
    db,
    *,
    point: KnowledgePoint,
    source_type: str | None,
    limit: int,
) -> list[dict[str, Any]]:
    conditions = [
        KnowledgeChunk.knowledge_point_id == point.id,
        KnowledgeSource.school_id == point.school_id,
        KnowledgeSource.review_status == "approved",
        KnowledgeSource.deleted_at.is_(None),
    ]
    if source_type:
        conditions.append(KnowledgeSource.source_type == source_type)
    rows = list(
        (
            (
                await db.execute(
                    select(KnowledgeChunk, KnowledgeSource, KnowledgeChapter, StoredFile)
                    .join(KnowledgeSource, KnowledgeChunk.source_id == KnowledgeSource.id)
                    .outerjoin(
                        KnowledgeChapter, KnowledgeChunk.chapter_id == KnowledgeChapter.id
                    )
                    .outerjoin(StoredFile, KnowledgeSource.file_id == StoredFile.id)
                    .where(*conditions)
                    .order_by(KnowledgeChunk.chunk_index)
                    .limit(limit)
                )
            )
            .all()
        )
    )
    return [
        {
            "source_id": source.id,
            "title": source.title,
            "source_type": source.source_type,
            "source_version": source.source_version,
            "file_name": stored_file.original_name if stored_file else None,
            "chapter": chapter.title if chapter else None,
            "page": chunk.page,
            "chunk_index": chunk.chunk_index,
            "snippet": chunk.content[:400],
            "course": None,
            "trust_status": "approved",
        }
        for chunk, source, chapter, stored_file in rows
    ]


async def _catalog_resources(
    db,
    *,
    course: Course,
    source_type: str | None,
    limit: int,
) -> list[dict[str, Any]]:
    curriculum_source_ids = select(KnowledgePoint.source_id).where(
        KnowledgePoint.curriculum_course_id == course.curriculum_course_id,
        KnowledgePoint.status == "approved",
    )
    conditions = [
        KnowledgeSource.school_id == course.school_id,
        KnowledgeSource.review_status == "approved",
        KnowledgeSource.deleted_at.is_(None),
        or_(
            KnowledgeSource.course_id == course.id,
            and_(
                KnowledgeSource.source_type == "curriculum",
                KnowledgeSource.major_id == course.major_id,
                KnowledgeSource.id.in_(curriculum_source_ids),
            ),
        ),
    ]
    if source_type:
        conditions.append(KnowledgeSource.source_type == source_type)
    sources = list(
        (
            await db.execute(
                select(KnowledgeSource)
                .where(*conditions)
                .order_by(KnowledgeSource.created_at.desc())
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    if not sources:
        return []
    source_ids = [source.id for source in sources]
    chapters = list(
        (
            await db.execute(
                select(KnowledgeChapter)
                .where(KnowledgeChapter.source_id.in_(source_ids))
                .order_by(KnowledgeChapter.ordinal)
            )
        )
        .scalars()
        .all()
    )
    chunk_counts = {
        source_id: count
        for source_id, count in (
            await db.execute(
                select(KnowledgeChunk.source_id, func.count())
                .where(KnowledgeChunk.source_id.in_(source_ids))
                .group_by(KnowledgeChunk.source_id)
            )
        ).all()
    }
    files = {
        item.id: item.original_name
        for item in (
            await db.execute(
                select(StoredFile).where(
                    StoredFile.id.in_(
                        [source.file_id for source in sources if source.file_id]
                    )
                )
            )
        )
        .scalars()
        .all()
    }
    resources = []
    for source in sources:
        own_chapters = [item for item in chapters if item.source_id == source.id]
        resources.append(
            {
                "source_id": source.id,
                "title": source.title,
                "source_type": source.source_type,
                "source_version": source.source_version,
                "file_name": files.get(source.file_id or ""),
                "chapter_count": len(own_chapters),
                "chunk_count": int(chunk_counts.get(source.id, 0)),
                "chapters": [
                    {
                        "title": item.title,
                        "ordinal": item.ordinal,
                        "page_from": item.page_from,
                        "page_to": item.page_to,
                    }
                    for item in own_chapters[:10]
                ],
                "trust_status": "approved",
            }
        )
    return resources


async def _handler(arguments: dict[str, Any]) -> dict[str, Any]:
    conversation_id = current_conversation_id()
    query = str(arguments.get("query") or "").strip()
    point_id = str(arguments.get("knowledge_point_id") or "").strip() or None
    source_type = arguments.get("resource_type") or None
    if source_type == "all":
        source_type = None
    limit = max(1, min(10, int(arguments.get("limit") or 5)))
    course_id_arg = str(arguments.get("course_id") or "").strip() or None

    async with SessionLocal() as session:
        user = await resolve_current_user(session, conversation_id)
        if user is None:
            return _denied(
                "无法确定当前对话的登录用户，不能查询学习资源。", "unauthenticated"
            )

        if point_id:
            point = await session.get(KnowledgePoint, point_id)
            if point is None or not await knowledge_graph_service.point_visible(
                session, user=user, point=point
            ):
                return _denied(
                    "知识点不存在或不在你的可访问范围。", "point_forbidden"
                )
            resources = await _point_resources(
                session, point=point, source_type=source_type, limit=limit
            )
            return {
                "ok": True,
                "unknown": not resources,
                "mode": "knowledge_point",
                "caller": {"user_id": user.id, "role": user.role},
                "knowledge_point": {
                    "id": point.id,
                    "name": point.name,
                    "definition": point.definition,
                    "source_page": point.source_page,
                },
                "count": len(resources),
                "resources": resources,
                "message": (
                    "资源来自当前权限内的已审核知识点来源。"
                    if resources
                    else "该知识点暂无已审核学习资源，不能编造资料。"
                ),
                "guidance": _GUIDANCE,
            }

        if query:
            course = None
            if course_id_arg or conversation_id:
                course, denial = await resolve_course(
                    session,
                    user=user,
                    course_id=course_id_arg,
                    conversation_id=conversation_id,
                )
                if course is None and course_id_arg:
                    reason = denial or "course_forbidden"
                    return _denied(
                        _DENIAL_MESSAGES.get(reason, "无法查询学习资源。"), reason
                    )
            try:
                resources, data = await _search_resources(
                    session,
                    user=user,
                    query=query,
                    course_id=course.id if course else None,
                    source_type=source_type,
                    limit=limit,
                )
            except KnowledgeSearchError as exc:
                return _denied(f"学习资源检索被拒绝：{exc}", "search_rejected")
            return {
                "ok": True,
                "unknown": not resources,
                "mode": "search",
                "caller": {"user_id": user.id, "role": user.role},
                "course": (
                    {"id": course.id, "name": course.name} if course else None
                ),
                "query": query,
                "count": len(resources),
                "resources": resources,
                "message": data.get("message"),
                "guidance": _GUIDANCE,
            }

        course, denial = await resolve_course(
            session,
            user=user,
            course_id=course_id_arg,
            conversation_id=conversation_id,
        )
        if course is None:
            reason = denial or "course_forbidden"
            return _denied(_DENIAL_MESSAGES.get(reason, "无法查询学习资源。"), reason)
        resources = await _catalog_resources(
            session, course=course, source_type=source_type, limit=limit
        )
        return {
            "ok": True,
            "unknown": not resources,
            "mode": "catalog",
            "caller": {"user_id": user.id, "role": user.role},
            "course": {"id": course.id, "name": course.name, "term": course.term},
            "count": len(resources),
            "resources": resources,
            "message": (
                "以下为该课程权限内可见的已审核学习资源。"
                if resources
                else "该课程暂无已审核学习资源，不能编造资料。"
            ),
            "guidance": _GUIDANCE,
        }


def build_tool() -> ToolDefinition:
    return ToolDefinition(
        name=_NAME,
        description=(
            "查询当前课程的学习资源：教材、课程资料与培养方案来源，可按自然语言主题"
            "或知识点定位，返回来源标题、章节、页码、文件与可信状态。"
            "只返回当前权限内的已审核资源；没有资料时返回 unknown=true，禁止编造。"
            "Mia 在给出复习资料、讲义页码或学习资源清单时必须使用本工具。"
        ),
        parameters=_PARAMETERS,
        handler=_handler,
        timeout_seconds=25,
        category="data",
        risk_level="low",
        security_level="restricted",
        max_retries=1,
        tags=["course", "resource", "material", "knowledge", "mia"],
    )
