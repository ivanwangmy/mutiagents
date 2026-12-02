"""Mia 学情查询工具。

统计全部由后端 `app.services.learning_service` 确定性计算；本工具只负责：

1. 通过当前对话解析真实登录用户（学生/教师）；
2. 校验课程权限（学生须在课、教师须为课程负责人）；
3. 返回结构化统计，并写一条访问审计。

工具不做掌握度评分，也不把提问次数当作掌握程度。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import Conversation, Course, CourseMember
from app.security.roles import STUDENT, TEACHER
from app.services import learning_service
from app.services.mia_knowledge import current_conversation_id, resolve_current_user
from app.tools.base import ToolDefinition

_NAME = "learning_analytics_query"

_PARAMETERS: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "mode": {
            "type": "string",
            "enum": ["auto", "student", "class"],
            "default": "auto",
            "description": (
                "查询模式。学生默认查个人学情；教师查班级学情必须用 class 且提供 course_id。"
            ),
        },
        "course_id": {
            "type": ["string", "null"],
            "description": "限定课程；学生只能查自己已加入的课程，教师只能查自己负责的课程。",
        },
        "days": {
            "type": "integer",
            "minimum": 1,
            "maximum": 90,
            "default": 30,
            "description": "统计窗口天数，默认 30 天。",
        },
    },
    "required": [],
}

_GUIDANCE = [
    "先说明数据来源与统计窗口，再解释数字；不要给出掌握度评分。",
    "提问次数、对话反馈只代表交互行为，不能等同于掌握程度。",
    "客观测评、对话困难、学生自述三类信号必须分开陈述。",
    "data_insufficient=true 时直接说明数据不足，不得编造统计或推测趋势。",
]


def _denied(message: str, *, reason: str) -> dict[str, Any]:
    return {
        "ok": False,
        "unknown": True,
        "scope": "none",
        "reason": reason,
        "message": message,
        "data_insufficient": True,
        "guidance": _GUIDANCE,
    }


async def _handler(arguments: dict[str, Any]) -> dict[str, Any]:
    mode = arguments.get("mode") or "auto"
    course_id = (arguments.get("course_id") or None) or None
    days = int(arguments.get("days") or 30)
    days = max(1, min(90, days))

    conversation_id = current_conversation_id()
    async with SessionLocal() as session:
        user = await resolve_current_user(session, conversation_id)
        if user is None:
            return _denied(
                "无法确定当前对话的登录用户，因此不能读取学情数据；请在已登录的课程对话中查询。",
                reason="unauthenticated",
            )

        if user.role == STUDENT:
            if mode == "class":
                return _denied(
                    "学生只能查看自己的个人学情，不能查询班级聚合数据。",
                    reason="forbidden_scope",
                )
            course = None
            if course_id:
                course = await session.get(Course, course_id)
                if course is None or course.deleted_at is not None:
                    return _denied("课程不存在或已归档。", reason="course_not_found")
                member = (
                    await session.execute(
                        select(CourseMember.id).where(
                            CourseMember.course_id == course.id,
                            CourseMember.user_id == user.id,
                            CourseMember.left_at.is_(None),
                        )
                    )
                ).scalar_one_or_none()
                if member is None:
                    return _denied(
                        "你不在该课程中，无法读取该课程学情。",
                        reason="not_member",
                    )
            data = await learning_service.build_student_overview(
                session, student=user, days=days, course_id=course.id if course else None
            )
            await learning_service.log_access(
                session,
                actor=user,
                scope="personal",
                purpose="agent_query",
                endpoint="tool:learning_analytics_query",
                course_id=course.id if course else None,
                subject_student_id=user.id,
                result_count=data["total_events"],
            )
            return {
                "ok": True,
                "unknown": False,
                "scope": "student",
                "caller": {
                    "user_id": user.id,
                    "role": user.role,
                    "school_id": user.school_id,
                },
                "guidance": _GUIDANCE,
                **data,
            }

        if user.role == TEACHER:
            if mode == "student":
                return _denied(
                    "教师没有个人学生学情；请使用 class 模式并指定自己负责的 course_id。",
                    reason="wrong_mode",
                )
            if not course_id and conversation_id:
                # 课程上下文中的对话默认查询当前课程，避免模型遗漏 course_id。
                conversation = await session.get(Conversation, conversation_id)
                if conversation is not None:
                    course_id = conversation.course_id
            if not course_id:
                return _denied(
                    "教师查询班级学情必须指定 course_id（自己负责的课程）。",
                    reason="course_required",
                )
            course = await session.get(Course, course_id)
            if course is None or course.deleted_at is not None:
                return _denied("课程不存在或已归档。", reason="course_not_found")
            if course.teacher_id != user.id:
                return _denied(
                    "只能查看自己负责课程的班级学情。", reason="not_course_owner"
                )
            data = await learning_service.build_course_overview(
                session, course=course, days=days
            )
            await learning_service.log_access(
                session,
                actor=user,
                scope="class",
                purpose="agent_query",
                endpoint="tool:learning_analytics_query",
                course_id=course.id,
                result_count=data["total_events"],
            )
            return {
                "ok": True,
                "unknown": False,
                "scope": "class",
                "caller": {
                    "user_id": user.id,
                    "role": user.role,
                    "school_id": user.school_id,
                },
                "guidance": _GUIDANCE,
                **data,
            }

        return _denied(
            "管理员不能通过 Agent 读取课程学情。", reason="forbidden_role"
        )


def build_tool() -> ToolDefinition:
    return ToolDefinition(
        name=_NAME,
        description=(
            "查询当前登录用户的真实学情统计。学生查个人：近期学习记录、反复出现的疑问、"
            "需复习项、测验/作业表现、自我反馈；教师查自己负责课程的班级聚合："
            "知识点提问分布、测评提交与平均得分率、常见错误、学生反馈、薄弱知识点、趋势。"
            "所有数字由后端确定性计算；无数据时返回 data_insufficient=true。"
            "禁止把提问次数当成掌握程度，禁止在无数据时编造统计。"
            "Mia 在回答学习情况、复习建议、班级学情相关问题时必须先调用本工具。"
        ),
        parameters=_PARAMETERS,
        handler=_handler,
        timeout_seconds=30,
        category="data",
        risk_level="low",
        security_level="restricted",
        max_retries=1,
        tags=["learning", "analytics", "mia", "privacy"],
    )
