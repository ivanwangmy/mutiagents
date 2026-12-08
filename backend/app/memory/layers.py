"""五层记忆的分层读取接口。

层级边界（不得混用）：

1. ``session``：LangGraph Checkpointer，保存当前对话连续性；
2. ``student``：学生个体记忆，按学校/课程/学生隔离，必须有证据；
3. ``course``：课程知识记忆，只读数据库中的画像、知识点/先修关系、资源与
   聚合易错点（不包含任何学生身份）；
4. ``experience``：教学经验记忆，只读已验证/已生效经验；
5. ``evaluation``：测试评估记录，第五阶段接入；当前明确返回不可用，
   不生成任何伪造记录。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, or_, select

from app.core.config import settings
from app.memory.runtime import memory_runtime
from app.memory.student import student_memory_manager
from app.models import (
    Course,
    CurriculumCourse,
    CurriculumVersion,
    KnowledgeEvidence,
    KnowledgeLink,
    KnowledgePoint,
    KnowledgeSource,
)
from app.services import course_profile_service

MEMORY_LAYERS = ("session", "student", "course", "experience", "evaluation")


def session_layer(
    *,
    conversation_id: str | None = None,
    task_id: str | None = None,
    agent_id: str | None = None,
) -> dict[str, Any]:
    checkpointer = memory_runtime.checkpointer
    configured = settings.checkpointer_backend not in {"", "none"}
    return {
        "layer": "session",
        "available": checkpointer is not None,
        "configured": configured,
        "backend": settings.checkpointer_backend,
        "conversation_id": conversation_id,
        "thread_id": (
            f"task:{task_id}:{agent_id}" if task_id and agent_id else None
        ),
    }


async def student_layer(
    *,
    school_id: str | None,
    course_id: str | None,
    student_id: str | None,
    query: str | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    if not school_id or not course_id or not student_id:
        return {
            "layer": "student",
            "available": False,
            "reason": "student_or_course_missing",
            "items": [],
            "isolation": "school+course+student",
        }
    if query:
        items = await student_memory_manager.retrieve(
            school_id=school_id,
            course_id=course_id,
            student_id=student_id,
            query=query,
            limit=limit,
        )
    else:
        items = [
            {
                "key": row.get("key"),
                "content": row.get("content"),
                "memory_type": row.get("memory_type"),
                "confidence": row.get("confidence"),
                "evidence": list(row.get("evidence") or []),
            }
            for row in await student_memory_manager.list(
                school_id=school_id, course_id=course_id, student_id=student_id
            )
            if row.get("status") == "active"
        ][: (limit or settings.student_memory_retrieval_limit)]
    return {
        "layer": "student",
        "available": True,
        "count": len(items),
        "items": items,
        "isolation": "school+course+student",
        "evidence_required": True,
    }


async def course_layer(
    db,
    *,
    school_id: str,
    course_id: str,
    point_ids: list[str] | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    course = await db.get(Course, course_id)
    if (
        course is None
        or course.deleted_at is not None
        or course.school_id != school_id
    ):
        return {
            "layer": "course",
            "available": False,
            "reason": "course_not_found",
            "items": {},
        }

    warnings: list[str] = []
    profile = await course_profile_service.find_profile_for_course(db, course=course)
    profile_payload: dict[str, Any] | None = None
    if profile is None:
        warnings.append("course_profile_missing")
    else:
        curriculum_course = await db.get(CurriculumCourse, course.curriculum_course_id)
        version = await db.get(CurriculumVersion, course.curriculum_version_id)
        profile_payload = course_profile_service.profile_payload(
            profile,
            curriculum_course=curriculum_course,
            version=version,
            course=course,
        )

    point_conditions = [
        KnowledgePoint.school_id == school_id,
        KnowledgePoint.status == "approved",
    ]
    if course.curriculum_course_id:
        point_conditions.append(
            or_(
                KnowledgePoint.course_id == course_id,
                KnowledgePoint.curriculum_course_id == course.curriculum_course_id,
            )
        )
    else:
        point_conditions.append(KnowledgePoint.course_id == course_id)
    if point_ids:
        point_conditions.append(KnowledgePoint.id.in_(point_ids))
    points = list(
        (
            await db.execute(
                select(KnowledgePoint)
                .where(*point_conditions)
                .order_by(KnowledgePoint.name)
                .limit(max(limit * 3, 30))
            )
        )
        .scalars()
        .all()
    )
    point_map = {point.id: point for point in points}
    if not points:
        warnings.append("knowledge_points_missing")

    links: list[KnowledgeLink] = []
    if point_map:
        links = list(
            (
                await db.execute(
                    select(KnowledgeLink)
                    .where(
                        KnowledgeLink.status == "approved",
                        KnowledgeLink.evidence.is_not(None),
                        KnowledgeLink.evidence != "",
                        or_(
                            KnowledgeLink.from_point_id.in_(point_map),
                            KnowledgeLink.to_point_id.in_(point_map),
                        ),
                    )
                    .order_by(KnowledgeLink.confidence.desc())
                    .limit(limit)
                )
            )
            .scalars()
            .all()
        )
    if not links:
        warnings.append("knowledge_links_missing")

    source_ids = {point.source_id for point in points if point.source_id}
    source_scope = [KnowledgeSource.course_id == course_id]
    if source_ids:
        source_scope.append(KnowledgeSource.id.in_(source_ids))
    sources = list(
        (
            await db.execute(
                select(KnowledgeSource)
                .where(
                    KnowledgeSource.school_id == school_id,
                    KnowledgeSource.review_status == "approved",
                    KnowledgeSource.deleted_at.is_(None),
                    or_(*source_scope),
                )
                .order_by(KnowledgeSource.created_at.desc())
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    if not sources:
        warnings.append("learning_resources_missing")

    misconception_rows = list(
        (
            await db.execute(
                select(
                    KnowledgeEvidence.knowledge_point_id,
                    func.count(KnowledgeEvidence.id),
                )
                .where(
                    KnowledgeEvidence.school_id == school_id,
                    KnowledgeEvidence.course_id == course_id,
                    KnowledgeEvidence.correct.is_(False),
                    KnowledgeEvidence.knowledge_point_id.is_not(None),
                )
                .group_by(KnowledgeEvidence.knowledge_point_id)
                .having(func.count(KnowledgeEvidence.id) >= 2)
                .order_by(func.count(KnowledgeEvidence.id).desc())
                .limit(10)
            )
        ).all()
    )
    missing_point_ids = {
        point_id
        for point_id, _count in misconception_rows
        if point_id not in point_map
    }
    if missing_point_ids:
        extra_points = list(
            (
                await db.execute(
                    select(KnowledgePoint).where(
                        KnowledgePoint.id.in_(missing_point_ids)
                    )
                )
            )
            .scalars()
            .all()
        )
        point_map.update({point.id: point for point in extra_points})
    misconceptions = [
        {
            "knowledge_point_id": point_id,
            "name": point_map[point_id].name if point_id in point_map else None,
            "error_count": int(count),
        }
        for point_id, count in misconception_rows
    ]

    return {
        "layer": "course",
        "available": True,
        "course": {"id": course.id, "name": course.name},
        "profile": profile_payload,
        "points": [
            {
                "id": point.id,
                "name": point.name,
                "definition": point.definition,
                "difficulty": point.difficulty,
                "source_id": point.source_id,
                "source_page": point.source_page,
            }
            for point in points[:limit]
        ],
        "links": [
            {
                "id": link.id,
                "from_point_id": link.from_point_id,
                "from_point": point_map[link.from_point_id].name
                if link.from_point_id in point_map
                else None,
                "to_point_id": link.to_point_id,
                "to_point": point_map[link.to_point_id].name
                if link.to_point_id in point_map
                else None,
                "relation_type": link.relation_type,
                "evidence": link.evidence,
                "confidence": link.confidence,
            }
            for link in links[:limit]
        ],
        "resources": [
            {
                "id": source.id,
                "title": source.title,
                "source_type": source.source_type,
                "source_version": source.source_version,
                "review_status": source.review_status,
            }
            for source in sources
        ],
        "misconceptions": misconceptions,
        "warnings": warnings,
        "aggregation": "course_level_without_student_ids",
    }


async def experience_layer(
    db,
    *,
    school_id: str,
    course_id: str | None = None,
    point_ids: list[str] | None = None,
    limit: int = 5,
) -> dict[str, Any]:
    from app.services.teaching_experience_service import retrieve_for_context

    items = await retrieve_for_context(
        db,
        school_id=school_id,
        course_id=course_id,
        point_ids=point_ids,
        limit=limit,
    )
    warnings: list[str] = []
    if not course_id and not point_ids:
        warnings.append("experience_scope_unbounded")
    return {
        "layer": "experience",
        "available": True,
        "count": len(items),
        "statuses": ["active"],
        "items": items,
        "warnings": warnings,
    }


async def evaluation_layer(
    db,
    *,
    school_id: str,
    course_id: str | None = None,
    limit: int = 5,
) -> dict[str, Any]:
    from app.services.evaluation_service import list_evaluations, serialize_evaluation

    rows = await list_evaluations(
        db, school_id=school_id, course_id=course_id, limit=limit
    )
    return {
        "layer": "evaluation",
        "available": True,
        "count": len(rows),
        "items": [serialize_evaluation(row) for row in rows],
        "isolation": "school+course+evaluation_run",
        "message": "只读取真实评测记录，不使用伪造评分。",
    }


async def memory_snapshot(
    db,
    *,
    school_id: str,
    course_id: str,
    student_id: str | None = None,
    point_ids: list[str] | None = None,
    query: str | None = None,
    conversation_id: str | None = None,
    task_id: str | None = None,
    agent_id: str | None = None,
) -> dict[str, Any]:
    """返回五层记忆快照；每层独立标注可用性与隔离范围。"""
    return {
        "layers": {
            "session": session_layer(
                conversation_id=conversation_id, task_id=task_id, agent_id=agent_id
            ),
            "student": await student_layer(
                school_id=school_id,
                course_id=course_id,
                student_id=student_id,
                query=query,
            ),
            "course": await course_layer(
                db, school_id=school_id, course_id=course_id, point_ids=point_ids
            ),
            "experience": await experience_layer(
                db, school_id=school_id, course_id=course_id, point_ids=point_ids
            ),
            "evaluation": await evaluation_layer(
                db, school_id=school_id, course_id=course_id
            ),
        },
        "isolation": {
            "session": "conversation+task+agent",
            "student": "school+course+student",
            "course": "school+course",
            "experience": "school+course+knowledge_point",
            "evaluation": "school+course+evaluation_run",
        },
    }
