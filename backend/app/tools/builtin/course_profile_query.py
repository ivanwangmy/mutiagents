"""Mia 课程画像查询工具：只返回数据库中的真实画像与完整性。"""

from __future__ import annotations

from typing import Any

from app.db.session import SessionLocal
from app.models import Course, CurriculumCourse, CurriculumVersion
from app.services import course_profile_service
from app.services.mia_knowledge import current_conversation_id, resolve_current_user
from app.tools.base import ToolDefinition
from app.tools.builtin.knowledge_access import can_read_course

_NAME = "course_profile_query"

_PARAMETERS: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "course_id": {
            "type": ["string", "null"],
            "description": "课程 ID；省略时使用当前对话绑定课程。",
        }
    },
    "required": [],
}

_GUIDANCE = [
    "课程画像来自管理员/授课教师维护的数据；缺失字段不得编造。",
    "completeness < 0.5 或 limited_profile=true 时，明确说明画像不完整并采用通用教学策略。",
]


def _denied(message: str, reason: str) -> dict[str, Any]:
    return {
        "ok": False,
        "unknown": True,
        "reason": reason,
        "message": message,
        "guidance": _GUIDANCE,
    }


async def _handler(arguments: dict[str, Any]) -> dict[str, Any]:
    conversation_id = current_conversation_id()
    async with SessionLocal() as session:
        user = await resolve_current_user(session, conversation_id)
        if user is None:
            return _denied(
                "无法确定当前对话的登录用户，不能读取课程画像。", "unauthenticated"
            )
        course_id = (arguments.get("course_id") or None) or None
        if not course_id and conversation_id:
            from app.models import Conversation

            conversation = await session.get(Conversation, conversation_id)
            course_id = conversation.course_id if conversation else None
        if not course_id:
            return _denied("当前对话没有绑定课程，无法查询课程画像。", "course_required")
        course = await session.get(Course, course_id)
        if course is None or not await can_read_course(session, user=user, course=course):
            return _denied("课程不存在或你无权访问该课程。", "course_forbidden")
        profile = await course_profile_service.find_profile_for_course(
            session, course=course
        )
        if profile is None:
            return {
                "ok": True,
                "unknown": True,
                "reason": "profile_missing",
                "course": {"id": course.id, "name": course.name},
                "completeness": 0.0,
                "limited_profile": True,
                "profile": None,
                "message": "该课程尚未维护课程画像，不能编造课程目标、重点或评价方式。",
                "guidance": _GUIDANCE,
            }
        curriculum_course = await session.get(
            CurriculumCourse, profile.curriculum_course_id
        )
        version = await session.get(CurriculumVersion, profile.curriculum_version_id)
        payload = course_profile_service.profile_payload(
            profile,
            curriculum_course=curriculum_course,
            version=version,
            course=course,
        )
        return {
            "ok": True,
            "unknown": False,
            "caller": {"user_id": user.id, "role": user.role},
            "profile": payload,
            "completeness": payload["completeness"],
            "limited_profile": payload["limited_profile"],
            "missing_fields": payload["missing_fields"],
            "message": (
                "课程画像不完整，请说明缺失项并使用通用教学策略。"
                if payload["limited_profile"]
                else "课程画像来自真实配置，可结合教学目标与重难点。"
            ),
            "guidance": _GUIDANCE,
        }


def build_tool() -> ToolDefinition:
    return ToolDefinition(
        name=_NAME,
        description=(
            "查询当前课程的课程画像：课程类型、定位、目标、核心领域、教学重点/难点、"
            "教学方式、实践程度、后续课程与评价方式，以及 0-1 完整性。"
            "画像缺失或不完整时必须如实说明，禁止编造课程目标或难点。"
            "Mia 在回答课程定位、教学目标、课程重难点相关问题时使用。"
        ),
        parameters=_PARAMETERS,
        handler=_handler,
        timeout_seconds=15,
        category="data",
        risk_level="low",
        security_level="restricted",
        max_retries=1,
        tags=["course", "profile", "mia", "curriculum"],
    )
