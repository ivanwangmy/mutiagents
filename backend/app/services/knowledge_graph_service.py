"""知识点关系图谱查询：先修、后续、相关与课程级先修。

所有查询默认只返回 ``status=approved`` 的关系；未审核关系单独放在
``candidates`` 中，并明确标记 status，避免被当作确定事实。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Course,
    CurriculumCourse,
    CurriculumVersion,
    KnowledgeLink,
    KnowledgePoint,
    KnowledgeSource,
    User,
)

RELATION_TYPES = ("prerequisite", "successor", "related", "cross_course", "contains")
RELATED_TYPES = ("related", "cross_course", "contains")


def _relation_kind(link: KnowledgeLink, point_id: str) -> str:
    if link.relation_type == "prerequisite":
        return "prerequisite" if link.to_point_id == point_id else "successor"
    if link.relation_type == "successor":
        return "successor" if link.from_point_id == point_id else "prerequisite"
    return "related"


async def _point_map(
    db: AsyncSession, point_ids: set[str], user: User | None = None
) -> dict[str, dict[str, Any]]:
    if not point_ids:
        return {}
    rows = (
        await db.execute(
            select(KnowledgePoint, KnowledgeSource)
            .join(KnowledgeSource, KnowledgePoint.source_id == KnowledgeSource.id)
            .where(
                KnowledgePoint.id.in_(point_ids),
                KnowledgePoint.status == "approved",
                KnowledgeSource.review_status == "approved",
                KnowledgeSource.deleted_at.is_(None),
            )
        )
    ).all()
    if user is not None:
        rows = [(point, source) for point, source in rows
                if await point_visible(db, user=user, point=point)]
    return {
        point.id: {
            "id": point.id,
            "name": point.name,
            "course_id": point.course_id,
            "curriculum_course_id": point.curriculum_course_id,
            "status": point.status,
            "difficulty": point.difficulty,
            "importance": point.importance,
            "cognitive_level": point.cognitive_level,
            "source_id": point.source_id,
            "source_title": source.title,
            "source_page": point.source_page,
            "chapter_id": point.chapter_id,
            "source_version": source.source_version,
            "review_status": source.review_status,
        }
        for point, source in rows
    }


async def get_point_relations(
    db: AsyncSession,
    *,
    point_id: str,
    approved_only: bool = True,
    limit: int = 5,
    user: User | None = None,
) -> dict[str, Any]:
    """返回某知识点的先修/后续/相关关系及未审核候选。"""
    point = await db.get(KnowledgePoint, point_id)
    if point is None or (user is not None and not await point_visible(db, user=user, point=point)):
        return {"point": None, "prerequisites": [], "successors": [], "related": [], "candidates": []}

    rows = list(
        (
            await db.execute(
                select(KnowledgeLink).where(
                    or_(
                        KnowledgeLink.from_point_id == point_id,
                        KnowledgeLink.to_point_id == point_id,
                    )
                )
            )
        )
        .scalars()
        .all()
    )
    if approved_only:
        approved = [row for row in rows if row.status == "approved"]
        candidates = [row for row in rows if row.status != "approved"]
    else:
        approved = list(rows)
        candidates = []

    other_ids = {
        row.to_point_id if row.from_point_id == point_id else row.from_point_id
        for row in rows
    }
    points = await _point_map(db, other_ids, user=user)

    buckets: dict[str, list[dict[str, Any]]] = {
        "prerequisite": [],
        "successor": [],
        "related": [],
    }
    for link in approved:
        other_id = link.to_point_id if link.from_point_id == point_id else link.from_point_id
        kind = _relation_kind(link, point_id)
        other = points.get(other_id)
        if other is None:
            continue
        payload = {
            "id": link.id,
            "relation_type": link.relation_type,
            "direction": kind,
            "point": other,
            "evidence": link.evidence,
            "status": link.status,
            "confidence": link.confidence,
            "scope": link.scope,
            "version": link.version,
            "cross_course": bool(
                other.get("course_id")
                and point.course_id
                and other["course_id"] != point.course_id
            ),
        }
        buckets[kind].append(payload)

    candidate_payloads = []
    for link in candidates:
        other_id = link.to_point_id if link.from_point_id == point_id else link.from_point_id
        other = points.get(other_id)
        if other is None:
            continue
        candidate_payloads.append(
            {
                "id": link.id,
                "relation_type": link.relation_type,
                "direction": _relation_kind(link, point_id),
                "point": other,
                "evidence": link.evidence,
                "status": link.status,
                "confidence": link.confidence,
                "scope": link.scope,
            }
        )

    return {
        "point": (await _point_map(db, {point_id}, user=user)).get(point_id),
        "prerequisites": buckets["prerequisite"][:limit],
        "successors": buckets["successor"][:limit],
        "related": buckets["related"][:limit],
        "candidates": candidate_payloads[:limit],
    }


async def get_course_prerequisites(
    db: AsyncSession,
    *,
    curriculum_course_id: str | None,
    approved_only: bool = True,
) -> dict[str, Any]:
    from app.models import CurriculumPrerequisite

    if curriculum_course_id is None:
        return {
            "course": None,
            "prerequisites": [],
            "follow_ups": [],
            "warnings": ["当前课程未关联培养方案，无法查询先修/后续关系。"],
        }

    course = await db.get(CurriculumCourse, curriculum_course_id)
    if course is None:
        return {"course": None, "prerequisites": [], "follow_ups": [], "warnings": []}

    rows = list(
        (
            await db.execute(
                select(CurriculumPrerequisite, CurriculumCourse)
                .join(
                    CurriculumCourse,
                    CurriculumPrerequisite.prerequisite_course_id == CurriculumCourse.id,
                )
                .where(
                    CurriculumPrerequisite.curriculum_course_id == curriculum_course_id
                )
            )
        ).all()
    )
    follow_rows = list(
        (
            await db.execute(
                select(CurriculumPrerequisite, CurriculumCourse)
                .join(
                    CurriculumCourse,
                    CurriculumPrerequisite.curriculum_course_id == CurriculumCourse.id,
                )
                .where(
                    CurriculumPrerequisite.prerequisite_course_id == curriculum_course_id
                )
            )
        ).all()
    )

    def item(prerequisite, other, *, direction: str) -> dict[str, Any]:
        return {
            "id": prerequisite.id,
            "direction": direction,
            "curriculum_course_id": other.id,
            "name": other.name,
            "category": other.category,
            "credits": float(other.credits) if other.credits is not None else None,
            "status": prerequisite.status,
            "confidence": prerequisite.confidence,
            "source": prerequisite.source,
            "note": prerequisite.note,
            "evidence": prerequisite.evidence,
        }

    prerequisites = [
        item(prerequisite, other, direction="prerequisite")
        for prerequisite, other in rows
        if not approved_only or prerequisite.status == "approved"
    ]
    follow_ups = [
        item(prerequisite, other, direction="successor")
        for prerequisite, other in follow_rows
        if not approved_only or prerequisite.status == "approved"
    ]
    return {
        "course": {
            "id": course.id,
            "name": course.name,
            "category": course.category,
            "credits": float(course.credits) if course.credits is not None else None,
        },
        "prerequisites": prerequisites,
        "follow_ups": follow_ups,
        "warnings": (
            []
            if prerequisites or follow_ups
            else ["该课程在培养方案中没有已审核的先修/后续关系。"]
        ),
    }


async def point_visible(
    db: AsyncSession, *, user: User, point: KnowledgePoint
) -> bool:
    """与知识检索一致的可见性判断：同校、已审核来源、已审核知识点。"""
    if point.school_id != user.school_id or point.status != "approved":
        return False
    source = await db.get(KnowledgeSource, point.source_id)
    if source is None or source.deleted_at is not None or source.review_status != "approved":
        return False
    if user.role == "platform_admin":
        return True
    # 延迟导入：knowledge_search 依赖工具注册表，避免服务层循环导入。
    from app.services.knowledge_search import build_search_scope

    scope = await build_search_scope(db, user)
    if point.course_id and point.course_id in scope.course_ids:
        return True
    # 培养方案知识点：学生按专业、教师按本人开课访问已发布版本。
    if point.curriculum_course_id:
        version = (
            await db.get(CurriculumVersion, source.curriculum_version_id)
            if source.curriculum_version_id
            else None
        )
        if version is not None and version.status == "published" and version.deleted_at is None:
            if user.role == "student" and user.major_id == source.major_id:
                return True
            if user.role == "teacher" and point.curriculum_course_id:
                taught = (
                    await db.execute(
                        select(Course.id).where(
                            Course.teacher_id == user.id,
                            Course.curriculum_course_id == point.curriculum_course_id,
                            Course.deleted_at.is_(None),
                        )
                    )
                ).scalars().first()
                if taught is not None:
                    return True
    return False


async def search_point_graph_for_query(
    db: AsyncSession,
    *,
    user: User,
    query: str,
    course_id: str | None = None,
    limit: int = 5,
) -> dict[str, Any]:
    """按自然语言定位知识点并返回图谱；识别不到时返回空，不猜测。"""
    from app.services.knowledge_search import search_knowledge

    found = await search_knowledge(
        db,
        user=user,
        query=query,
        mode="hybrid",
        top_k=limit,
        course_id=course_id,
    )
    point_ids: list[str] = []
    for hit in found.get("results", []):
        point = hit.get("knowledge_point") or {}
        if point.get("id") and point["id"] not in point_ids:
            point_ids.append(point["id"])
    if not point_ids:
        return {
            "query": query,
            "unknown": True,
            "message": "知识库中未识别到可追溯的知识点，不能推断知识关系。",
            "points": [],
            "relations": [],
        }
    details = []
    for point_id in point_ids[:3]:
        details.append(
            await get_point_relations(db, point_id=point_id, approved_only=True, limit=5, user=user)
        )
    return {
        "query": query,
        "unknown": False,
        "message": "关系仅来自已审核知识点与已审核关系。",
        "points": [item["point"] for item in details if item["point"]],
        "relations": details,
    }
