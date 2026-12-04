"""课程关系查询工具：培养方案先修/后续 + 已审核跨课程知识关联。

只返回数据库中有明确记录的关系：

- 培养方案关系来自 ``CurriculumPrerequisite``（status=approved）；
- 跨课程知识关联来自 ``KnowledgeLink``（status=approved 且必须有 evidence）；
- 其他课程仅在当前用户可见范围内出现（本校 + 已选/已教课程，或已发布培养方案）。

没有记录时返回 ``unknown=true``，不按常识推断课程先后。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import aliased

from app.db.session import SessionLocal
from app.models import Course, CurriculumVersion, KnowledgeLink, KnowledgePoint, User
from app.security.roles import PLATFORM_ADMIN, STUDENT, TEACHER
from app.services import knowledge_graph_service
from app.services.knowledge_search import build_search_scope
from app.services.mia_knowledge import current_conversation_id, resolve_current_user
from app.tools.base import ToolDefinition
from app.tools.builtin.knowledge_access import resolve_course

_NAME = "course_relation_query"

_PARAMETERS: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "course_id": {
            "type": ["string", "null"],
            "description": "课程 ID；省略时使用当前对话绑定课程。",
        },
        "direction": {
            "type": "string",
            "enum": ["all", "prerequisite", "successor", "related"],
            "default": "all",
            "description": "查询方向：先修课程、后续课程、跨课程知识关联或全部。",
        },
        "limit": {
            "type": "integer",
            "minimum": 1,
            "maximum": 10,
            "default": 5,
            "description": "每类关系最多返回条数。",
        },
    },
    "required": [],
}

_GUIDANCE = [
    "先修/后续课程只来自已审核培养方案关系；knowledge_relations 只来自已审核且带证据的知识点关系。",
    "其他课程只在当前用户可见范围内返回；隐藏数量会写入 warnings。",
    "没有记录时如实说明课程关系未知，不得按常识推断课程先后。",
    "跨课程知识关联必须引用 evidence，不能只写课程名称。",
]

_DENIAL_MESSAGES = {
    "course_required": "当前对话没有绑定课程，无法查询课程关系。",
    "course_not_found": "课程不存在或不属于当前学校。",
    "course_forbidden": "你无权查看该课程的课程关系。",
}


def _denied(message: str, reason: str) -> dict[str, Any]:
    return {
        "ok": False,
        "unknown": True,
        "reason": reason,
        "message": message,
        "guidance": _GUIDANCE,
    }


async def _related_course_visible(
    db,
    *,
    user: User,
    scope,
    course: Course,
    current_course: Course,
) -> bool:
    """跨课程关联的可见性：本校 + 已选/已教，或已发布培养方案内。"""
    if course.school_id != user.school_id or course.deleted_at is not None:
        return False
    if user.role == PLATFORM_ADMIN:
        return True
    if course.id in scope.course_ids:
        return True
    version = await db.get(CurriculumVersion, course.curriculum_version_id)
    if version is None or version.status != "published" or version.deleted_at is not None:
        return False
    if user.role == STUDENT:
        return course.major_id == user.major_id
    if user.role == TEACHER:
        return course.curriculum_version_id == current_course.curriculum_version_id
    return False


async def _knowledge_relations(
    db,
    *,
    user: User,
    course: Course,
    limit: int,
) -> tuple[list[dict[str, Any]], int]:
    from_point = aliased(KnowledgePoint)
    to_point = aliased(KnowledgePoint)
    rows = list(
        (
            (
                await db.execute(
                    select(KnowledgeLink, from_point, to_point)
                    .join(from_point, KnowledgeLink.from_point_id == from_point.id)
                    .join(to_point, KnowledgeLink.to_point_id == to_point.id)
                    .where(
                        KnowledgeLink.status == "approved",
                        KnowledgeLink.evidence.is_not(None),
                        KnowledgeLink.evidence != "",
                        from_point.status == "approved",
                        to_point.status == "approved",
                        from_point.course_id.is_not(None),
                        to_point.course_id.is_not(None),
                        from_point.course_id != to_point.course_id,
                        or_(
                            from_point.course_id == course.id,
                            to_point.course_id == course.id,
                        ),
                    )
                    .order_by(KnowledgeLink.confidence.desc())
                    .limit(80)
                )
            )
            .all()
        )
    )
    if not rows:
        return [], 0

    other_ids = {
        to_point_row.course_id if from_point_row.course_id == course.id else from_point_row.course_id
        for _link, from_point_row, to_point_row in rows
    }
    courses = {
        item.id: item
        for item in (
            await db.execute(select(Course).where(Course.id.in_(other_ids)))
        )
        .scalars()
        .all()
    }
    scope = await build_search_scope(db, user)

    results: list[dict[str, Any]] = []
    hidden = 0
    seen: set[tuple[str, str]] = set()
    for link, from_point_row, to_point_row in rows:
        outgoing = from_point_row.course_id == course.id
        current_point = from_point_row if outgoing else to_point_row
        other_point = to_point_row if outgoing else from_point_row
        other_course = courses.get(other_point.course_id)
        if other_course is None or not await _related_course_visible(
            db, user=user, scope=scope, course=other_course, current_course=course
        ):
            hidden += 1
            continue
        key = (other_course.id, link.relation_type)
        if key in seen:
            continue
        seen.add(key)
        results.append(
            {
                "course": {
                    "id": other_course.id,
                    "name": other_course.name,
                    "term": other_course.term,
                    "class_name": other_course.class_name,
                    "curriculum_course_id": other_course.curriculum_course_id,
                },
                "relation_type": link.relation_type,
                "direction": "current_to_other" if outgoing else "other_to_current",
                "current_point": {"id": current_point.id, "name": current_point.name},
                "other_point": {"id": other_point.id, "name": other_point.name},
                "evidence": link.evidence,
                "confidence": link.confidence,
            }
        )
        if len(results) >= limit:
            break
    return results, hidden


async def _handler(arguments: dict[str, Any]) -> dict[str, Any]:
    conversation_id = current_conversation_id()
    async with SessionLocal() as session:
        user = await resolve_current_user(session, conversation_id)
        if user is None:
            return _denied(
                "无法确定当前对话的登录用户，不能查询课程关系。", "unauthenticated"
            )
        if user.role not in {PLATFORM_ADMIN, STUDENT, TEACHER}:
            return _denied("当前角色不能查询课程关系。", "forbidden_role")

        course, denial = await resolve_course(
            session,
            user=user,
            course_id=arguments.get("course_id"),
            conversation_id=conversation_id,
        )
        if course is None:
            reason = denial or "course_forbidden"
            return _denied(_DENIAL_MESSAGES.get(reason, "无法查询课程关系。"), reason)

        direction = str(arguments.get("direction") or "all")
        if direction not in {"all", "prerequisite", "successor", "related"}:
            direction = "all"
        limit = max(1, min(10, int(arguments.get("limit") or 5)))

        curriculum = await knowledge_graph_service.get_course_prerequisites(
            session,
            curriculum_course_id=course.curriculum_course_id,
            approved_only=True,
        )
        prerequisites = list(curriculum.get("prerequisites") or [])
        follow_ups = list(curriculum.get("follow_ups") or [])
        knowledge_relations, hidden = await _knowledge_relations(
            session, user=user, course=course, limit=limit
        )

        if direction == "prerequisite":
            follow_ups = []
            knowledge_relations = []
        elif direction == "successor":
            prerequisites = []
            knowledge_relations = []
        elif direction == "related":
            prerequisites = []
            follow_ups = []

        warnings = list(curriculum.get("warnings") or [])
        if hidden:
            warnings.append(
                f"有 {hidden} 条跨课程知识关联所属课程不在你的可见范围，已隐藏。"
            )
        selected = prerequisites[:limit] + follow_ups[:limit] + knowledge_relations
        unknown = not selected
        if unknown:
            warnings.append("没有查到已审核的课程关系，不能按常识推断课程先后。")

        return {
            "ok": True,
            "unknown": unknown,
            "caller": {"user_id": user.id, "role": user.role},
            "course": {
                "id": course.id,
                "name": course.name,
                "term": course.term,
                "curriculum_course_id": course.curriculum_course_id,
            },
            "curriculum_course": curriculum.get("course"),
            "direction": direction,
            "prerequisites": prerequisites[:limit],
            "follow_ups": follow_ups[:limit],
            "knowledge_relations": knowledge_relations,
            "warnings": warnings,
            "message": (
                "课程关系仅来自已审核培养方案与已审核知识点关系。"
                if not unknown
                else "没有查到已审核的课程关系。"
            ),
            "guidance": _GUIDANCE,
        }


def build_tool() -> ToolDefinition:
    return ToolDefinition(
        name=_NAME,
        description=(
            "查询某门课程在培养方案中的已审核先修/后续课程，以及与其他课程之间"
            "带证据的已审核知识关联。返回课程名称、关系类型、方向、知识点与证据；"
            "没有记录时返回 unknown=true，禁止按常识推断课程先后。"
            "Mia 在回答“这门课需要先学什么/和哪些课程相关”时必须使用本工具。"
        ),
        parameters=_PARAMETERS,
        handler=_handler,
        timeout_seconds=20,
        category="data",
        risk_level="low",
        security_level="restricted",
        max_retries=1,
        tags=["course", "curriculum", "prerequisite", "relation", "mia"],
    )
