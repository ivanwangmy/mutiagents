"""例题 / 练习题生成工具（真实模型生成，强制知识库证据约束）。

生成前先检索当前用户权限内的已审核知识片段；没有片段时直接返回
``generated=false``，不允许模型只凭内部知识编题。模型输出必须为每个题目
标注来源编号，未引用有效来源的题目会被丢弃并记录 warning。

本工具只负责生成教学材料，不把生成结果当作课程事实；来源、模型名与
token 用量都会原样返回，供 Agent 与审计核对。
"""

from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy import select

from app.core.config import settings
from app.core.logging import get_logger
from app.db.session import SessionLocal
from app.model.base import ModelError
from app.model.registry import model_registry
from app.models import (
    KnowledgeChapter,
    KnowledgeChunk,
    KnowledgePoint,
    KnowledgeSource,
)
from app.services import knowledge_graph_service
from app.services.knowledge_search import KnowledgeSearchError, search_knowledge
from app.services.mia_knowledge import current_conversation_id, resolve_current_user
from app.tools.base import ToolDefinition
from app.tools.builtin.knowledge_access import resolve_course

logger = get_logger(__name__)

_NAME = "exercise_generate"

MAX_SOURCES = 6
MAX_SOURCE_CHARS = 500
MAX_ITEMS = 5
MIN_QUESTION_CHARS = 8
_MODEL_MAX_TOKENS = 1200

_PARAMETERS: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "kind": {
            "type": "string",
            "enum": ["example", "practice"],
            "default": "example",
            "description": "example=带步骤的例题；practice=练习题（题目与答案分离）。",
        },
        "course_id": {
            "type": ["string", "null"],
            "description": "课程 ID；省略时使用当前对话绑定课程。",
        },
        "knowledge_point_id": {
            "type": ["string", "null"],
            "description": "知识点 ID；优先于 topic，并使用该知识点的已审核片段作为依据。",
        },
        "topic": {
            "type": ["string", "null"],
            "maxLength": 200,
            "description": "自然语言主题，例如“需求价格弹性”；与 knowledge_point_id 二选一。",
        },
        "difficulty": {
            "type": "string",
            "enum": ["basic", "medium", "advanced"],
            "default": "basic",
            "description": "题目难度。",
        },
        "count": {
            "type": "integer",
            "minimum": 1,
            "maximum": MAX_ITEMS,
            "default": 1,
            "description": "生成题目数量，最多 5 道。",
        },
        "include_answer": {
            "type": "boolean",
            "default": True,
            "description": "是否在输出中给出参考答案。",
        },
        "progression": {
            "type": "boolean",
            "default": False,
            "description": "用户要求难度递增时设为 true；题间改变推理层次或迁移任务，不能只是换数。",
        },
    },
    "required": ["kind"],
}

_GUIDANCE = [
    "生成内容必须引用已审核资料片段；没有资料时如实返回 generated=false，不得凭模型内部知识编题。",
    "引用时保留来源编号、标题、章节与页码；不得编造页码或教材事实。",
    "生成结果属于教学草稿，Agent 需要核对来源后再呈现给学习者。",
]

_DENIAL_MESSAGES = {
    "course_required": "生成题目需要课程上下文，请指定 course_id 或在课程对话中调用。",
    "course_not_found": "课程不存在或不属于当前学校。",
    "course_forbidden": "你无权使用该课程的资料生成题目。",
}

_SYSTEM_PROMPT = """你是教学材料生成器。只能使用用户提供的资料片段出题，严禁引入片段之外的教材事实、页码、数据或研究结论。

要求：
1. kind=example 时给出完整解题步骤；kind=practice 时题目与答案分离，可给简短提示。
2. 每道题必须填写 source_refs，只能使用给定编号（如 s1、s2），至少一个有效编号。
3. 不要编造资料中没有的数字、定义或页码；资料不足时返回空 items 并说明原因。
3.0 先判断资料是否覆盖题目主题。若片段只含课程管理信息（课程名称、课程类别、学分、学时、建议学期、考核方式、开课单位等）而没有该主题的学科内容，视为不足以出题：items 返回空数组，notes 写明“资料仅覆盖课程信息，不足以生成该主题的练习题”。不得用课程管理信息拼凑练习题。
3.1 progression=true 时，在给定资料支持的范围内由直接运用到反向求解、比较/解释或情境迁移；每题说明新增要求。只换数字不是递进。资料不足以支持递进时如实在 notes 中说明，不伪造教学效果。
3.1a 先选择不同的解题任务，再组织题干。三题不能都是代入同一个点弹性公式；可分别计算、比较或反向推断、分析条件与结论，前提是给定资料支持。使用资料已有数字与公式，不创造未经来源支持的新数据。最终逐题检查所需操作是否实际不同，难度标签不能替代任务变化。
3.2 这些是依据资料组织的新练习，不是资料原题；SYNTHETIC 是合成测试资料，approved 不代表真人审核。
3.3 include_answer=false 时不返回答案和完整解题步骤，只保留题干及必要提示。
3.4 各题默认独立情境；只有逐个观测点均满足同一函数时才声明共用情境。不同片段的观测数据与函数不得擅自合并。逐题代入核对参数、单位、定义域和答案；原始条件矛盾应说明，不改写资料数字来消除冲突。
3.5 收入最大化不等于利润最大化；没有成本信息不能给出利润最优结论。不同题之间可增加推理要求，不必强行使用同一组数据。
4. 只输出一个 JSON 对象，不要 markdown 代码块：
{"items":[{"question":"题目","steps":["步骤"],"answer":"参考答案","source_refs":["s1"],"difficulty":"basic"}],"notes":"补充说明"}
"""


def _denied(message: str, reason: str) -> dict[str, Any]:
    return {
        "ok": False,
        "generated": False,
        "unknown": True,
        "reason": reason,
        "message": message,
        "guidance": _GUIDANCE,
    }


def _extract_json(text: str) -> dict[str, Any] | None:
    cleaned = re.sub(r"^```[a-zA-Z]*\s*", "", text.strip())
    cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        value = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


async def _point_sources(
    db, *, point: KnowledgePoint, limit: int = MAX_SOURCES
) -> list[dict[str, Any]]:
    rows = list(
        (
            (
                await db.execute(
                    select(KnowledgeChunk, KnowledgeSource, KnowledgeChapter)
                    .join(KnowledgeSource, KnowledgeChunk.source_id == KnowledgeSource.id)
                    .outerjoin(
                        KnowledgeChapter, KnowledgeChunk.chapter_id == KnowledgeChapter.id
                    )
                    .where(
                        KnowledgeChunk.knowledge_point_id == point.id,
                        KnowledgeSource.school_id == point.school_id,
                        KnowledgeSource.review_status == "approved",
                        KnowledgeSource.deleted_at.is_(None),
                    )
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
            "chapter": chapter.title if chapter else None,
            "page": chunk.page,
            "content": chunk.content[:MAX_SOURCE_CHARS],
        }
        for chunk, source, chapter in rows
    ]


async def _search_sources(
    db, *, user, query: str, course_id: str | None, limit: int = MAX_SOURCES
) -> list[dict[str, Any]]:
    data = await search_knowledge(
        db,
        user=user,
        query=query,
        mode="hybrid",
        top_k=limit,
        course_id=course_id,
    )
    sources = []
    seen: set[str] = set()
    for hit in data.get("results") or []:
        source = hit.get("source") or {}
        source_id = source.get("id")
        if not source_id or source_id in seen:
            continue
        seen.add(source_id)
        sources.append(
            {
                "source_id": source_id,
                "title": source.get("title"),
                "chapter": (hit.get("chapter") or {}).get("title"),
                "page": (hit.get("location") or {}).get("page"),
                "content": str(hit.get("content") or "")[:MAX_SOURCE_CHARS],
            }
        )
        if len(sources) >= limit:
            break
    return sources


async def _generate_items(
    *,
    kind: str,
    difficulty: str,
    count: int,
    include_answer: bool,
    topic: str | None,
    sources: list[dict[str, Any]],
    progression: bool = False,
) -> tuple[list[dict[str, Any]], str, dict[str, int]]:
    """调用真实模型生成原始题目；解析与来源校验由调用方完成。"""
    reference_lines = []
    for index, source in enumerate(sources, start=1):
        reference_lines.append(
            f"[s{index}] 《{source.get('title') or '未知来源'}》"
            f" 章节：{source.get('chapter') or '未标注'} 页码：{source.get('page') or '未标注'}\n"
            f"内容：{source.get('content') or ''}"
        )
    user_prompt = (
        f"类型：{kind}\n难度：{difficulty}\n数量：{count}\n"
        f"是否给出答案：{'是' if include_answer else '否'}\n"
        f"progression={'true' if progression else 'false'}（为 true 时每题增加推理或迁移要求）\n"
        f"主题：{topic or '见资料片段'}\n\n"
        "资料片段：\n" + "\n\n".join(reference_lines)
    )
    provider = model_registry.get(
        model=settings.model_name,
        temperature=0.4,
        max_tokens=min(_MODEL_MAX_TOKENS, settings.max_output_tokens),
    )
    response = await provider.complete(
        [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        response_format={"type": "json_object"},
        max_tokens=min(_MODEL_MAX_TOKENS, settings.max_output_tokens),
        temperature=0.4,
    )
    data = _extract_json(response.content) or {}
    raw_items = data.get("items")
    items = raw_items if isinstance(raw_items, list) else []
    usage = {
        "prompt_tokens": response.usage.prompt_tokens,
        "completion_tokens": response.usage.completion_tokens,
    }
    return items, response.model or settings.model_name, usage


def _validate_items(
    raw_items: list[dict[str, Any]],
    *,
    ref_map: dict[str, dict[str, Any]],
    count: int,
    difficulty: str,
    include_answer: bool,
) -> tuple[list[dict[str, Any]], list[str]]:
    items: list[dict[str, Any]] = []
    warnings: list[str] = []
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        question = str(raw.get("question") or "").strip()
        if len(question) < MIN_QUESTION_CHARS:
            continue
        refs = list(
            dict.fromkeys(
                str(value)
                for value in (raw.get("source_refs") or [])
                if str(value) in ref_map
            )
        )
        if not refs:
            warnings.append(f"丢弃未引用有效来源的题目：{question[:30]}")
            continue
        steps = [
            str(step).strip()
            for step in (raw.get("steps") or [])
            if isinstance(step, (str, int, float)) and str(step).strip()
        ]
        answer = str(raw.get("answer") or "").strip()
        if include_answer and not answer:
            warnings.append(f"题目缺少参考答案：{question[:30]}")
        items.append(
            {
                "question": question,
                "steps": steps if include_answer else [],
                "answer": (answer or None) if include_answer else None,
                "difficulty": str(raw.get("difficulty") or difficulty),
                "source_refs": refs,
                "sources": [
                    {
                        "source_id": ref_map[ref].get("source_id"),
                        "title": ref_map[ref].get("title"),
                        "chapter": ref_map[ref].get("chapter"),
                        "page": ref_map[ref].get("page"),
                    }
                    for ref in refs
                ],
            }
        )
        if len(items) >= count:
            break
    return items, warnings


async def _handler(arguments: dict[str, Any]) -> dict[str, Any]:
    kind = str(arguments.get("kind") or "example")
    if kind not in {"example", "practice"}:
        raise ValueError("kind 必须是 example 或 practice")
    difficulty = str(arguments.get("difficulty") or "basic")
    if difficulty not in {"basic", "medium", "advanced"}:
        raise ValueError("difficulty 必须是 basic、medium 或 advanced")
    count = max(1, min(MAX_ITEMS, int(arguments.get("count") or 1)))
    include_answer = bool(arguments.get("include_answer", True))
    progression = bool(arguments.get("progression", False))
    topic = str(arguments.get("topic") or "").strip() or None
    point_id = str(arguments.get("knowledge_point_id") or "").strip() or None
    course_id_arg = str(arguments.get("course_id") or "").strip() or None
    conversation_id = current_conversation_id()

    async with SessionLocal() as session:
        user = await resolve_current_user(session, conversation_id)
        if user is None:
            return _denied(
                "无法确定当前对话的登录用户，不能生成教学题目。", "unauthenticated"
            )

        course = None
        if course_id_arg:
            course, denial = await resolve_course(
                session,
                user=user,
                course_id=course_id_arg,
                conversation_id=conversation_id,
            )
            if course is None:
                reason = denial or "course_forbidden"
                return _denied(_DENIAL_MESSAGES.get(reason, "无法生成教学题目。"), reason)
        elif conversation_id:
            # 课堂对话绑定了课程时优先限定该课程；没有绑定则按用户可访问范围检索。
            course, _denial = await resolve_course(
                session,
                user=user,
                course_id=None,
                conversation_id=conversation_id,
            )
        if not point_id and not topic and course is None:
            return _denied(_DENIAL_MESSAGES["course_required"], "course_required")

        point = None
        if point_id:
            point = await session.get(KnowledgePoint, point_id)
            if point is None or not await knowledge_graph_service.point_visible(
                session, user=user, point=point
            ):
                return _denied("知识点不存在或不在你的可访问范围。", "point_forbidden")
            sources = await _point_sources(session, point=point)
            grounding_topic = point.name
        else:
            if not topic:
                raise ValueError("必须提供 topic 或 knowledge_point_id")
            try:
                sources = await _search_sources(
                    session,
                    user=user,
                    query=topic,
                    course_id=course.id if course else None,
                )
            except KnowledgeSearchError as exc:
                return _denied(f"资料检索被拒绝：{exc}", "search_rejected")
            grounding_topic = topic

        if not sources:
            return {
                "ok": True,
                "generated": False,
                "generated_by_model": False,
                "unknown": True,
                "reason": "no_grounding",
                "message": (
                    "当前权限内没有找到已审核资料片段，不能凭模型内部知识出题；"
                    "请先补充课程资料或换一个知识点。"
                ),
                "sources": [],
                "guidance": _GUIDANCE,
            }

        if not settings.model_configured:
            return {
                "ok": False,
                "generated": False,
                "generated_by_model": False,
                "unknown": False,
                "reason": "model_not_configured",
                "message": "模型未配置，无法生成教学题目。",
                "sources": sources,
                "guidance": _GUIDANCE,
            }

        try:
            raw_items, model_name, usage = await _generate_items(
                kind=kind,
                difficulty=difficulty,
                count=count,
                include_answer=include_answer,
                topic=grounding_topic,
                sources=sources,
                progression=progression,
            )
        except ModelError as exc:
            logger.warning("题目生成模型调用失败：%s", exc)
            return {
                "ok": False,
                "generated": False,
                "generated_by_model": True,
                "unknown": False,
                "reason": "model_error",
                "message": f"模型生成失败：{exc}",
                "sources": sources,
                "guidance": _GUIDANCE,
            }

        source_ref_map = {
            f"s{index}": source for index, source in enumerate(sources, start=1)
        }
        items, warnings = _validate_items(
            raw_items,
            ref_map=source_ref_map,
            count=count,
            difficulty=difficulty,
            include_answer=include_answer,
        )
        if not items:
            return {
                "ok": True,
                "generated": False,
                "generated_by_model": True,
                "unknown": True,
                "reason": "no_grounded_items",
                "message": "模型没有返回引用有效来源的题目，结果已丢弃。",
                "items": [],
                "sources": sources,
                "model": model_name,
                "usage": usage,
                "warnings": warnings,
                "guidance": _GUIDANCE,
            }

        return {
            "ok": True,
            "generated": True,
            "generated_by_model": True,
            "unknown": False,
            "kind": kind,
            "difficulty": difficulty,
            "count": len(items),
            "items": items,
            "sources": sources,
            "model": model_name,
            "usage": usage,
            "warnings": warnings,
            "message": (
                "题目由真实模型基于已审核资料生成；请核对来源后再呈现给学习者。"
            ),
            "guidance": _GUIDANCE,
        }


def build_tool() -> ToolDefinition:
    return ToolDefinition(
        name=_NAME,
        description=(
            "基于当前权限内的已审核课程资料生成例题或练习题。先检索资料片段，"
            "再由真实模型生成，并为每道题标注来源编号、标题、章节与页码；"
            "没有资料或模型未引用有效来源时返回 generated=false，绝不凭内部知识编题。"
            "Alex 用于讲解例题，Mia 用于生成练习与巩固题。"
        ),
        parameters=_PARAMETERS,
        handler=_handler,
        timeout_seconds=90,
        category="general",
        risk_level="low",
        security_level="restricted",
        max_retries=0,
        tags=["teaching", "exercise", "example", "practice", "model", "grounded"],
    )
