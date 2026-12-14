"""课程知识检索工具（各 Agent 复用，跨学科通用）。

这是第 5 轮统一知识服务 `app.services.knowledge_search.search_knowledge` 面向
Agent 的唯一入口。工具 handler 不直接接收用户，而是通过
`app.core.agent_context.agent_tool_runtime` 拿到当前对话，再解析出真实登录用户，
从而沿用第 5 轮的学校 / 专业 / 课程权限过滤。工具本身不绑定任何固定专业。

注意：旧的 `knowledge_retrieval` 工具仍用于项目本地 MD/TXT 文档，二者不合并。
"""

from __future__ import annotations

from typing import Any

from app.services.mia_knowledge import compact_hit, search_for_current_user
from app.tools.base import ToolDefinition


_NAME = "major_knowledge_search"

_PARAMETERS: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "query": {
            "type": "string",
            "minLength": 1,
            "maxLength": 300,
            "description": "要检索的知识点、概念或课程问题，例如“机会成本”“矩阵乘法”“Python 列表推导”。不限定专业。",
        },
        "mode": {
            "type": "string",
            "enum": ["keyword", "semantic", "hybrid"],
            "default": "hybrid",
            "description": "检索模式：keyword 精确关键词，semantic 非神经语义，hybrid 混合（默认）。",
        },
        "top_k": {
            "type": "integer",
            "minimum": 1,
            "maximum": 20,
            "default": 10,
            "description": "最多返回的结果数，默认 10。",
        },
        "min_score": {
            "type": "number",
            "minimum": 0,
            "maximum": 1,
            "default": 0.12,
            "description": "最低相关性阈值，默认 0.12；低于阈值的内容视为知识库未知。",
        },
        "sort": {
            "type": "string",
            "enum": ["relevance", "newest", "oldest", "course", "source"],
            "default": "relevance",
            "description": "结果排序方式，默认相关性。",
        },
        "course_id": {
            "type": ["string", "null"],
            "description": "限定当前课程范围；学生/教师的课程外检索会被权限拒绝。",
        },
        "source_type": {
            "type": ["string", "null"],
            "enum": [None, "curriculum", "course_material", "textbook", "reference"],
            "description": "按来源类型过滤。",
        },
    },
    "required": ["query"],
}


async def _handler(arguments: dict[str, Any]) -> dict[str, Any]:
    data = await search_for_current_user(
        query=arguments["query"],
        mode=arguments.get("mode", "hybrid"),
        top_k=arguments.get("top_k", 10),
        min_score=arguments.get("min_score", 0.12),
        sort=arguments.get("sort", "relevance"),
        course_id=arguments.get("course_id") or None,
        source_type=arguments.get("source_type") or None,
    )
    retrieval = data.get("retrieval") or {}
    hits = [compact_hit(hit) for hit in data.get("results", [])]
    return {
        "ok": True,
        "scoped": data.get("scoped", False),
        "caller": data.get("caller"),
        "query": data.get("query", arguments.get("query")),
        "mode": data.get("mode", arguments.get("mode", "hybrid")),
        "count": data.get("count", 0),
        "unknown": data.get("unknown", True),
        "retrieval_status": data.get("retrieval_status"),
        "reason": data.get("reason"),
        "coverage": data.get("coverage"),
        "scope": data.get("scope"),
        "message": data.get("message"),
        "results": hits,
        "retrieval": {
            "pgvector_enabled": retrieval.get("pgvector_enabled", False),
            "fallback": retrieval.get("fallback", False),
            "fallback_reason": retrieval.get("fallback_reason"),
            "semantic_notice": retrieval.get("semantic_notice"),
            "candidate_count": retrieval.get("candidate_count"),
            "candidate_truncated": retrieval.get("candidates_truncated", False),
            "candidates_truncated": retrieval.get("candidates_truncated"),
            "keyword_backend": retrieval.get("keyword_backend"),
            "semantic_backend": retrieval.get("semantic_backend"),
        },
    }


def build_tool() -> ToolDefinition:
    return ToolDefinition(
        name=_NAME,
        description=(
            "在已审核的课程资料、教材、课件与培养方案等来源中检索知识点（跨学科通用，不限定专业）。"
            "仅返回当前登录用户权限范围内、可追溯到来源/章节/页码的结果；"
            "找不到时返回 unknown=true，必须如实告知，不得编造。"
            "当回答需要课程或知识库依据时调用本工具；是否使用取决于问题需要，不由 Agent 身份强制触发。"
        ),
        parameters=_PARAMETERS,
        handler=_handler,
        timeout_seconds=30,
        category="data",
        risk_level="low",
        security_level="restricted",
        max_retries=1,
        tags=["knowledge", "retrieval", "mia", "rag"],
    )
