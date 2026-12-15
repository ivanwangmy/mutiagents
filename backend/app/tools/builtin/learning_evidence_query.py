"""Mia 学生知识掌握证据查询工具：区分接触、掌握证据与重复错误。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import Conversation, Course, CourseMember, User
from app.security.roles import PLATFORM_ADMIN, STUDENT, TEACHER
from app.services import learning_evidence_service, learning_service
from app.services.mia_knowledge import current_conversation_id, resolve_current_user
from app.tools.base import ToolDefinition

_NAME = "learning_evidence_query"

_PARAMETERS: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "course_id": {
            "type": ["string", "null"],
            "description": "课程 ID；省略时使用当前对话绑定课程。",
        },
        "student_id": {
            "type": ["string", "null"],
            "description": "学生 ID。学生只能查自己；教师必须指定且只能查自己课程的学生。",
        },
        "knowledge_point_id": {
            "type": ["string", "null"],
            "description": "可选：只查询某个知识点的证据。",
        },
        "days": {
            "type": "integer",
            "minimum": 1,
            "maximum": 365,
            "default": 180,
            "description": "证据窗口天数，默认 180 天。",
        },
    },
    "required": [],
}

_GUIDANCE = [
    "提问只代表接触过知识点，不能据此判断掌握或未掌握。",
    "掌握结论只来自客观测评按知识点拆分得分；verdict 必须原样解释。",
    "no_evidence / contacted_only / insufficient_evidence 时不得推测学生会或不会。",
    "学生只能读自己；教师只能读自己课程的学生；不得透露其他学生数据。",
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
                "无法确定当前对话的登录用户，不能读取知识掌握证据。", "unauthenticated"
            )
        if user.role == PLATFORM_ADMIN:
            return _denied("管理员不通过 Agent 读取学生掌握证据。", "forbidden_role")
        if user.role not in {STUDENT, TEACHER}:
            return _denied("当前角色不能读取掌握证据。", "forbidden_role")

        course_id = (arguments.get("course_id") or None) or None
        if not course_id and conversation_id:
            conversation = await session.get(Conversation, conversation_id)
            course_id = conversation.course_id if conversation else None
        if not course_id:
            return _denied("必须指定 course_id 或在课程对话中查询。", "course_required")
        course = await session.get(Course, course_id)
        if course is None or course.deleted_at is not None:
            return _denied("课程不存在或已归档。", "course_not_found")

        student_id = (arguments.get("student_id") or None) or None
        if user.role == STUDENT:
            if student_id and student_id != user.id:
                return _denied(
                    "学生只能查询自己的知识掌握证据。", "forbidden_scope"
                )
            # 修复（测试报告 P1-4）：学生只能查询自己已加入（在课）的课程证据，
            # 与 learning_analytics_query 的成员校验保持一致。
            membership = (
                await session.execute(
                    select(CourseMember.id).where(
                        CourseMember.course_id == course_id,
                        CourseMember.user_id == user.id,
                        CourseMember.left_at.is_(None),
                    )
                )
            ).scalar_one_or_none()
            if membership is None:
                return _denied("你不是该课程的在课成员，不能查询该课程证据。", "not_member")
            student_id = user.id
        elif user.role == TEACHER:
            if not student_id:
                return _denied(
                    "教师查询掌握证据必须指定自己课程中的 student_id。",
                    "student_required",
                )
            if course.teacher_id != user.id:
                return _denied("只能读取自己负责课程的学生证据。", "not_course_owner")

        allowed = await learning_evidence_service.access_allowed(
            session, actor=user, student_id=student_id, course_id=course_id
        )
        if not allowed:
            return _denied("无权读取该学生的课程掌握证据。", "forbidden_scope")

        point_id = (arguments.get("knowledge_point_id") or None) or None
        days = max(1, min(365, int(arguments.get("days") or 180)))
        payload = await learning_evidence_service.collect_evidence(
            session,
            student_id=student_id,
            course_id=course_id,
            point_ids=[point_id] if point_id else None,
            days=days,
            refresh=True,
        )
        await learning_service.log_access(
            session,
            actor=user,
            scope="personal" if user.id == student_id else "class",
            purpose="agent_query",
            endpoint="tool:learning_evidence_query",
            course_id=course_id,
            subject_student_id=student_id,
            result_count=len(payload.get("evidence") or []),
        )
        insufficient = not payload.get("evidence")
        return {
            "ok": True,
            "unknown": False,
            "scope": "student" if user.role == STUDENT else "class",
            "caller": {"user_id": user.id, "role": user.role},
            "data_insufficient": insufficient,
            "guidance": _GUIDANCE,
            **payload,
        }


def build_tool() -> ToolDefinition:
    return ToolDefinition(
        name=_NAME,
        description=(
            "查询学生在某课程的知识掌握证据：区分仅接触（提问/反馈）、客观测评正确、"
            "重复错误与证据不足，并给出 verdict 与置信度。数据由后端从学习事件和测评结果"
            "确定性派生，不做模型推断。学生只能查自己，教师只能查自己课程的学生。"
            "Mia 在判断先修掌握情况、学习困难或个性化建议前必须调用本工具。"
        ),
        parameters=_PARAMETERS,
        handler=_handler,
        timeout_seconds=20,
        category="data",
        risk_level="low",
        security_level="restricted",
        max_retries=1,
        tags=["learning", "evidence", "prerequisite", "mia", "privacy"],
    )
