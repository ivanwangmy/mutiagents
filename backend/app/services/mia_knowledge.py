"""Mia 课程知识检索能力的共享执行层（跨学科通用，不绑定固定专业）。

`major_knowledge_search` 工具与课程知识教学 Skill 的真实处理逻辑都走这里：
解析当前对话的登录用户，再调用第 5 轮统一服务 `search_knowledge`，确保
「可追溯到来源 / 章节 / 页码」和「权限内可见」。

不在本模块内做任何语义理解或答案生成——它只返回结构化检索证据，解释与教学
加工由 Skill 与模型在结果之上完成。
"""

from __future__ import annotations

from typing import Any

from app.core.agent_context import agent_tool_runtime
from app.db.session import SessionLocal
from app.models import Conversation, TaskExecution, User
from app.services.knowledge_search import KnowledgeSearchError, search_knowledge

UNSCOPED_MESSAGE = (
    "无法确定当前对话的登录用户，因此没有可追溯的课程知识来源；"
    "请在已登录的课程对话中检索。不要根据模型内部知识编造来源。"
)


def current_conversation_id() -> str | None:
    runtime = agent_tool_runtime.get()
    return runtime.conversation_id if runtime else None


async def resolve_current_user(session, conversation_id: str | None) -> User | None:
    """解析当前工具调用的“发言用户”。

    修复（测试报告 P1-5）：旧实现只取 conversation.created_by，共享课程会话里
    学生 B 发言时仍按创建者 A 取数，可能把 A 的学情讲给 B。现在优先取本次任务
    TaskExecution.context_user_id（send_message 时按当前登录用户写入），
    仅当任务缺失该字段时回退到会话创建者以保持历史兼容。
    """
    runtime = agent_tool_runtime.get()
    task_id = runtime.task_id if runtime else None
    if task_id:
        task = await session.get(TaskExecution, task_id)
        if task is not None and task.context_user_id:
            user = await session.get(User, task.context_user_id)
            if user is not None:
                return user
    if not conversation_id:
        return None
    conversation = await session.get(Conversation, conversation_id)
    if conversation is None or not getattr(conversation, "created_by", None):
        return None
    return await session.get(User, conversation.created_by)


async def search_for_current_user(
    *,
    query: str,
    mode: str = "hybrid",
    top_k: int = 10,
    min_score: float = 0.12,
    sort: str = "relevance",
    course_id: str | None = None,
    source_type: str | None = None,
) -> dict[str, Any]:
    """按当前登录用户权限检索课程知识；未登录或权限不足时返回结构化 unknown。"""
    conversation_id = current_conversation_id()
    async with SessionLocal() as session:
        user = await resolve_current_user(session, conversation_id)
        if user is None:
            return {
                "unknown": True,
                "retrieval_status": "access_denied",
                "reason": "unauthenticated",
                "count": 0,
                "scoped": False,
                "message": UNSCOPED_MESSAGE,
                "results": [],
                "retrieval": {"pgvector_enabled": False, "semantic_degraded": True},
            }
        try:
            data = await search_knowledge(
                session,
                user=user,
                query=query,
                mode=mode,
                top_k=top_k,
                min_score=min_score,
                sort=sort,
                course_id=course_id or None,
                source_type=source_type or None,
            )
        except KnowledgeSearchError as exc:
            return {
                "unknown": True,
                "retrieval_status": "access_denied" if exc.kind == "permission" else "invalid_request",
                "reason": exc.kind,
                "count": 0,
                "scoped": True,
                "message": f"课程知识检索被拒绝：{exc}",
                "results": [],
            }
    data["scoped"] = True
    data["scope"] = {"school_id": user.school_id, "effective_course_filter": course_id or None}
    data["caller"] = {
        "user_id": user.id,
        "role": user.role,
        "school_id": user.school_id,
    }
    return data


def compact_hit(hit: dict[str, Any]) -> dict[str, Any]:
    source = hit.get("source") or {}
    chapter = hit.get("chapter") or {}
    location = hit.get("location") or {}
    point = hit.get("knowledge_point")
    related = [
        {
            "name": item.get("name"),
            "relation_type": item.get("relation_type"),
            "direction": item.get("direction"),
            "cross_course": item.get("cross_course"),
            "evidence": item.get("evidence"),
            "course_name": item.get("course_name"),
        }
        for item in (hit.get("related_points") or [])
        if item.get("evidence")
    ][:8]
    return {
        "chunk_id": hit.get("chunk_id"),
        "knowledge_point_id": point.get("id") if point else None,
        "course_id": (hit.get("course") or {}).get("id"),
        "chapter_id": chapter.get("id") or location.get("chapter_id"),
        "knowledge_point": point.get("name") if point else None,
        "point_status": point.get("status") if point else None,
        "snippet": hit.get("content"),
        "score": hit.get("score"),
        "keyword_score": hit.get("keyword_score"),
        "semantic_score": hit.get("semantic_score"),
        "trust_status": hit.get("trust_status"),
        "source": {
            "id": source.get("id"),
            "title": source.get("title"),
            "source_type": source.get("source_type"),
            "source_version": source.get("source_version"),
            "review_status": source.get("review_status"),
            "original_name": source.get("original_name"),
        },
        "course": (hit.get("course") or {}).get("name"),
        "chapter": chapter.get("title"),
        "page": location.get("page"),
        "chunk_index": location.get("chunk_index"),
        "related_points": related,
    }


__all__ = [
    "UNSCOPED_MESSAGE",
    "current_conversation_id",
    "resolve_current_user",
    "search_for_current_user",
    "compact_hit",
]
