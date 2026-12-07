"""Mia 知识图谱查询工具：先修/后续/相关关系，只返回已审核关系。"""

from __future__ import annotations

from typing import Any

from app.db.session import SessionLocal
from app.models import KnowledgePoint, User
from app.security.roles import PLATFORM_ADMIN, STUDENT, TEACHER
from app.services import knowledge_graph_service
from app.services.mia_knowledge import current_conversation_id, resolve_current_user
from app.tools.base import ToolDefinition

_NAME = "knowledge_graph_query"

_PARAMETERS: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "query": {
            "type": ["string", "null"],
            "description": "自然语言描述的知识点，例如“导数的几何意义”。与 point_id 二选一。",
        },
        "point_id": {
            "type": ["string", "null"],
            "description": "已知知识点 ID；优先于 query。",
        },
        "course_id": {
            "type": ["string", "null"],
            "description": "限定课程范围；省略时使用当前对话课程。",
        },
    },
    "required": [],
}

_GUIDANCE = [
    "先修/后续/相关关系只来自已审核关系；candidates 中的未审核关系不得当作事实。",
    "识别不到知识点时如实说明知识库未知，不要根据常识编造先修链。",
]


def _denied(message: str, reason: str) -> dict[str, Any]:
    return {
        "ok": False,
        "unknown": True,
        "reason": reason,
        "message": message,
        "guidance": _GUIDANCE,
    }


async def _course_id_for(session, user: User, conversation_id: str | None) -> str | None:
    from app.models import Conversation

    if conversation_id:
        conversation = await session.get(Conversation, conversation_id)
        if conversation is not None:
            return conversation.course_id
    return None


async def _handler(arguments: dict[str, Any]) -> dict[str, Any]:
    conversation_id = current_conversation_id()
    async with SessionLocal() as session:
        user = await resolve_current_user(session, conversation_id)
        if user is None:
            return _denied(
                "无法确定当前对话的登录用户，不能查询知识关系。", "unauthenticated"
            )
        if user.role == PLATFORM_ADMIN:
            return _denied("管理员不通过 Agent 查询课程知识关系。", "forbidden_role")
        if user.role not in {STUDENT, TEACHER}:
            return _denied("当前角色不能查询知识关系。", "forbidden_role")

        course_id = (arguments.get("course_id") or None) or await _course_id_for(
            session, user, conversation_id
        )
        point_id = (arguments.get("point_id") or None) or None
        query = (arguments.get("query") or "").strip()
        course = None
        if course_id:
            from app.tools.builtin.knowledge_access import resolve_course
            course, denial = await resolve_course(session, user=user, course_id=course_id,
                                                  conversation_id=conversation_id)
            if denial:
                return _denied("课程不存在或不在你的可访问范围。", denial)

        if point_id:
            point = await session.get(KnowledgePoint, point_id)
            if point is None or not await knowledge_graph_service.point_visible(
                session, user=user, point=point
            ):
                return _denied("知识点不存在或不在你的可访问范围。", "point_forbidden")
            if course is not None and not (point.course_id == course.id or (
                point.course_id is None and point.curriculum_course_id == course.curriculum_course_id
            )):
                return _denied("知识点不属于指定课程范围。", "point_course_mismatch")
            graph = await knowledge_graph_service.get_point_relations(
                session, point_id=point_id, approved_only=True, limit=5, user=user
            )
            return {
                "ok": True,
                "unknown": False,
                "mode": "point",
                "scope": {"school_id": user.school_id, "effective_course_filter": course_id},
                "caller": {"user_id": user.id, "role": user.role},
                **graph,
                "guidance": _GUIDANCE,
            }

        if not query:
            return _denied("请提供 query 或 point_id。", "query_required")
        result = await knowledge_graph_service.search_point_graph_for_query(
            session,
            user=user,
            query=query,
            course_id=course_id or None,
            limit=5,
        )
        return {
            "ok": not result.get("unknown"),
            "scope": {"school_id": user.school_id, "effective_course_filter": course_id},
            "caller": {"user_id": user.id, "role": user.role},
            **result,
            "guidance": _GUIDANCE,
        }


def build_tool() -> ToolDefinition:
    return ToolDefinition(
        name=_NAME,
        description=(
            "查询知识点的已审核先修、后续、相关知识关系，或按自然语言定位知识点后返回图谱。"
            "结果带关系类型、证据、来源版本、置信度与审核状态；未审核关系放在 candidates，"
            "不得当作确定事实。识别不到知识点时返回 unknown=true，禁止编造知识关系。"
            "Mia 在回答“先修什么/和哪些知识有关/跨课程联系”时必须使用本工具。"
        ),
        parameters=_PARAMETERS,
        handler=_handler,
        timeout_seconds=20,
        category="data",
        risk_level="low",
        security_level="restricted",
        max_retries=1,
        tags=["knowledge", "graph", "prerequisite", "mia"],
    )
