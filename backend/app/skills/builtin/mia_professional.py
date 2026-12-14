"""Mia 的课程知识教学 Skill（跨学科通用）：真实输入 → 真实检索 → 结构化输出。

设计原则：
- 真实处理逻辑在 `execute_skill`（异步），统一调用
  `app.services.mia_knowledge.search_for_current_user`，即第 5 轮的
  `search_knowledge`，保证结果可追溯到来源/章节/页码，且遵守当前用户权限。
- `run` 是 registry 要求的同步 handler：空输入时只返回方法论（供 loader/audit），
  有效输入时桥接执行真实检索并把结果挂到 `SkillExecution.data`。
- 不在 Skill 内生成定义或结论性内容；只返回检索证据 + 教学加工结构，
  解释语言由模型在证据之上生成。
"""

from __future__ import annotations

import asyncio
from typing import Any

from app.services.mia_knowledge import compact_hit, search_for_current_user
from app.skills.base import SkillExecution, SkillSpec, build_execution

# 触发 Mia 课程知识教学 Skill 时建议模型调用的工具（registry 加载期会校验已注册）。
_REQUIRED_TOOL = "major_knowledge_search"

_METHODOLOGY: dict[str, tuple[list[str], list[str]]] = {
    "cross_course_knowledge_linking": (
        [
            "调用 major_knowledge_search 检索目标概念（hybrid 模式）。",
            "从结果的 related_points 中筛出 cross_course=true 的关联，保留 evidence。",
            "区分先修/后继/相关方向，按课程边界组织关联图。",
            "若结果 unknown，明确说明知识库未覆盖跨课程依据，不得猜测。",
        ],
        ["每个跨课程关联必须有 evidence 字段", "关联端点来自已审核知识点", "不得编造未在结果中出现的课程关系"],
    ),
    "learning_state_visualization": (
        [
            "对用户给出的每个概念逐一调用 major_knowledge_search。",
            "统计命中数、未命中数、是否存在先修关联缺口。",
            "输出覆盖地图：已掌握（命中且有来源）、薄弱（未命中或低分）、缺失先修。",
        ],
        ["未命中的概念必须标记为 unknown", "覆盖率数字来自真实检索计数", "不得把未命中标记为已掌握"],
    ),
    "learning_difficulty_prediction": (
        [
            "调用 major_knowledge_search 检索概念及其 related_points。",
            "识别先修链：prerequisite 指向的知识点是否在当前结果中出现。",
            "对缺少先修、关联多或来源页码分散的概念标记为潜在困难点。",
        ],
        ["困难判断必须引用检索到的关联或来源", "先修缺口来自 related_points 的 prerequisite 记录", "不得凭空预测困难"],
    ),
    "major_concept_explanation": (
        [
            "调用 major_knowledge_search 检索概念（优先 hybrid）。",
            "取 trust_status=approved 的结果，摘出定义/来源/章节/页码。",
            "基于证据给出 2-3 个递进追问，帮助学习者自检；证据不足时先问澄清问题。",
            "若 unknown，如实告知知识库没有该概念，不使用模型内部知识冒充。",
        ],
        ["解释必须引用至少一个 approved 来源", "未知结果不得编造定义", "追问应基于检索到的相关点"],
    ),
    "personalized_learning_path": (
        [
            "缺少学习目标或学习者画像时，先返回待补充字段，不生成路径。",
            "调用 major_knowledge_search 检索目标概念，沿 prerequisite 链回溯先修。",
            "按先修顺序输出学习节点，每个节点附来源与页码。",
        ],
        ["缺少必填画像时不得生成具体学习路径", "路径节点必须有来源依据", "先修顺序来自 related_points 的方向"],
    ),
    "teaching_reflection_assistant": (
        [
            "以教师视角调用 major_knowledge_search 检索课程/概念。",
            "提取来源中的案例、常见误区（misconceptions）与先修关系。",
            "生成教学反思清单：易误解点、可补充案例、建议核对的来源页码。",
        ],
        ["反思项必须可追溯到检索结果", "教师视角结果需遵守教师权限范围", "不得虚构学生表现数据"],
    ),
    "knowledge_point_relation_query": (
        [
            "调用 major_knowledge_search 检索知识点。",
            "汇总 related_points：按 relation_type 分组（prerequisite/successor/contains/related/cross_course）。",
            "输出关系图，每条边附 evidence 与来源。",
        ],
        ["每条关系边必须有 evidence", "方向信息 relation_type + direction 必须保留", "无证据的关联不得出现在图中"],
    ),
    "course_structure_analysis": (
        [
            "调用 major_knowledge_search 检索课程名或范围，sort=course。",
            "按章节/课程聚合知识点，统计每章知识点数量与覆盖来源。",
            "标记关联密集或先修多的章节为潜在难点，输出结构概览。",
        ],
        ["章节统计来自真实检索结果聚合", "难点标记需引用关联或来源证据", "不得凭空补全课程大纲"],
    ),
}


def _run_sync(coro):
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    raise RuntimeError(
        "mia_professional 的同步执行桥不能在运行中的事件循环内调用；"
        "请直接 await execute_skill(...) 的异步版本。"
    )


def _methodology(name: str) -> tuple[list[str], list[str]]:
    return _METHODOLOGY.get(name, (["调用 major_knowledge_search 获取证据。"], ["结果必须可追溯到来源"]))


def run(skill: SkillSpec, inputs: dict[str, Any]) -> SkillExecution:
    steps, checks = _methodology(skill.name)
    execution = build_execution(skill, inputs, steps, checks)
    required = skill.required_inputs
    if required and all(inputs.get(key) not in (None, "", [], {}) for key in required):
        execution.data = _run_sync(execute_skill(skill.name, inputs))
    return execution


async def _fetch(query: str, **kwargs) -> dict[str, Any]:
    return await search_for_current_user(query=query, **kwargs)


async def execute_skill(skill_name: str, inputs: dict[str, Any]) -> dict[str, Any]:
    if skill_name == "cross_course_knowledge_linking":
        return await _cross_course(inputs)
    if skill_name == "learning_state_visualization":
        return await _learning_state(inputs)
    if skill_name == "learning_difficulty_prediction":
        return await _difficulty_prediction(inputs)
    if skill_name == "major_concept_explanation":
        return await _concept_explanation(inputs)
    if skill_name == "personalized_learning_path":
        return await _learning_path(inputs)
    if skill_name == "teaching_reflection_assistant":
        return await _teaching_reflection(inputs)
    if skill_name == "knowledge_point_relation_query":
        return await _relation_query(inputs)
    if skill_name == "course_structure_analysis":
        return await _course_structure(inputs)
    raise KeyError(f"未知的 Mia 课程知识 Skill：{skill_name}")


def _hits(data: dict[str, Any]) -> list[dict[str, Any]]:
    return [compact_hit(hit) for hit in data.get("results", [])]


async def _cross_course(inputs: dict[str, Any]) -> dict[str, Any]:
    data = await _fetch(inputs["concept"], mode="hybrid", top_k=10)
    relations = []
    for hit in _hits(data):
        for item in hit["related_points"]:
            if item.get("cross_course"):
                relations.append(
                    {
                        "from": hit["knowledge_point"],
                        "to": item["name"],
                        "relation_type": item["relation_type"],
                        "direction": item["direction"],
                        "cross_course": True,
                        "course_name": item["course_name"],
                        "evidence": item["evidence"],
                        "source": hit["source"],
                    }
                )
    return {
        "concept": inputs["concept"],
        "unknown": data.get("unknown", True),
        "result_count": data.get("count", 0),
        "cross_course_relations": relations,
        "message": data.get("message"),
    }


async def _learning_state(inputs: dict[str, Any]) -> dict[str, Any]:
    concepts = inputs["concepts"]
    covered: list[dict[str, Any]] = []
    missing: list[str] = []
    for concept in concepts:
        data = await _fetch(concept, mode="keyword", top_k=3)
        if data.get("count", 0) > 0 and not data.get("unknown", True):
            hit = _hits(data)[0]
            covered.append(
                {
                    "concept": concept,
                    "knowledge_point": hit["knowledge_point"],
                    "source": hit["source"],
                    "chapter": hit["chapter"],
                    "page": hit["page"],
                }
            )
        else:
            missing.append(concept)
    return {
        "total": len(concepts),
        "covered_count": len(covered),
        "missing_count": len(missing),
        "covered": covered,
        "missing": missing,
        "coverage_rate": round(len(covered) / max(len(concepts), 1), 3),
    }


async def _difficulty_prediction(inputs: dict[str, Any]) -> dict[str, Any]:
    data = await _fetch(inputs["concept"], mode="hybrid", top_k=10)
    missing_prerequisites: list[str] = []
    relation_count = 0
    for hit in _hits(data):
        relation_count += len(hit["related_points"])
        for item in hit["related_points"]:
            if item.get("relation_type") == "prerequisite" and item.get("cross_course"):
                missing_prerequisites.append(
                    f"{hit['knowledge_point']} 依赖 {item['name']}（{item['course_name']}）：{item['evidence']}"
                )
    return {
        "concept": inputs["concept"],
        "unknown": data.get("unknown", True),
        "result_count": data.get("count", 0),
        "relation_count": relation_count,
        "predicted_difficulties": missing_prerequisites,
        "high_relation_density": relation_count >= 3,
    }


async def _concept_explanation(inputs: dict[str, Any]) -> dict[str, Any]:
    data = await _fetch(inputs["concept"], mode="hybrid", top_k=5)
    hits = _hits(data)
    approved = [h for h in hits if h["trust_status"] == "approved"]
    follow_ups: list[str] = []
    if approved:
        first = approved[0]
        related = [r["name"] for r in first["related_points"] if r.get("relation_type") == "prerequisite"]
        if related:
            follow_ups.append(f"你是否已经掌握先修内容：{', '.join(related[:3])}？")
        follow_ups.append(f"能否用自己的话复述 {first['knowledge_point']} 的定义？")
        follow_ups.append("这个概念在当前课程的哪个章节/页码出现？你能定位到吗？")
    return {
        "concept": inputs["concept"],
        "unknown": data.get("unknown", True),
        "approved_count": len(approved),
        "evidence": [
            {
                "knowledge_point": h["knowledge_point"],
                "definition": h["snippet"],
                "source": h["source"],
                "chapter": h["chapter"],
                "page": h["page"],
            }
            for h in approved
        ],
        "follow_up_questions": follow_ups,
        "message": data.get("message"),
    }


async def _learning_path(inputs: dict[str, Any]) -> dict[str, Any]:
    profile = inputs.get("student_profile") or {}
    target = inputs.get("target_concept") or ""
    missing_fields: list[str] = []
    if not target:
        missing_fields.append("target_concept")
    if not profile:
        missing_fields.append("student_profile")
    elif not profile.get("current_level"):
        # known_concepts 为空是合法的（表示尚未掌握任何先修），仅 current_level 必填
        missing_fields.append("student_profile.current_level")
    if missing_fields:
        return {
            "generated": False,
            "missing_fields": missing_fields,
            "clarifying_questions": [
                "你当前对这门课的掌握程度如何（入门/有基础/熟练）？",
                "你已经掌握了哪些相关概念？请列出 2-3 个。",
                "你希望在多长时间内达到什么目标？",
            ],
            "note": "缺少学习者画像时不生成具体学习路径，避免编造不适合的先修顺序。",
        }
    data = await _fetch(target, mode="hybrid", top_k=10)
    nodes: list[dict[str, Any]] = []
    for hit in _hits(data):
        if hit["knowledge_point"] not in [n["name"] for n in nodes]:
            nodes.append(
                {
                    "name": hit["knowledge_point"],
                    "source": hit["source"],
                    "chapter": hit["chapter"],
                    "page": hit["page"],
                    "prerequisites": [
                        r["name"] for r in hit["related_points"] if r.get("relation_type") == "prerequisite"
                    ],
                }
            )
    return {
        "generated": True,
        "target_concept": target,
        "unknown": data.get("unknown", True),
        "learning_nodes": nodes,
    }


async def _teaching_reflection(inputs: dict[str, Any]) -> dict[str, Any]:
    data = await _fetch(inputs["concept"], mode="hybrid", top_k=10)
    misconceptions: list[str] = []
    cases: list[dict[str, Any]] = []
    for hit in _hits(data):
        if hit.get("point_status") == "approved":
            # 检索分块的 snippet 可作为可追溯素材；不生成未检索到的内容
            cases.append(
                {
                    "knowledge_point": hit["knowledge_point"],
                    "source": hit["source"],
                    "chapter": hit["chapter"],
                    "page": hit["page"],
                }
            )
    return {
        "concept": inputs["concept"],
        "unknown": data.get("unknown", True),
        "approved_points_count": len([h for h in _hits(data) if h["trust_status"] == "approved"]),
        "misconceptions_to_verify": misconceptions,
        "cases_with_evidence": cases,
        "reflection_prompts": [
            "学生在这个知识点上最常见的误解来自检索到的哪个相关点？",
            "当前来源页码是否足以支撑课堂讲解，是否需要补充已审核资料？",
            "先修关系中是否存在学生普遍缺失的环节？",
        ],
    }


async def _relation_query(inputs: dict[str, Any]) -> dict[str, Any]:
    data = await _fetch(inputs["concept"], mode="hybrid", top_k=10)
    edges: list[dict[str, Any]] = []
    nodes: set[str] = set()
    for hit in _hits(data):
        if hit["knowledge_point"]:
            nodes.add(hit["knowledge_point"])
        for item in hit["related_points"]:
            if item.get("evidence"):
                edges.append(
                    {
                        "from": hit["knowledge_point"],
                        "to": item["name"],
                        "relation_type": item["relation_type"],
                        "direction": item["direction"],
                        "cross_course": item["cross_course"],
                        "evidence": item["evidence"],
                    }
                )
                if item["name"]:
                    nodes.add(item["name"])
    return {
        "concept": inputs["concept"],
        "unknown": data.get("unknown", True),
        "nodes": sorted(nodes),
        "edges": edges,
    }


async def _course_structure(inputs: dict[str, Any]) -> dict[str, Any]:
    data = await _fetch(inputs["course"], mode="keyword", top_k=20, sort="course")
    chapters: dict[str, list[dict[str, Any]]] = {}
    for hit in _hits(data):
        chapter = hit["chapter"] or "未分章"
        chapters.setdefault(chapter, []).append(
            {
                "knowledge_point": hit["knowledge_point"],
                "page": hit["page"],
                "relation_count": len(hit["related_points"]),
            }
        )
    difficult = [
        {"chapter": chapter, "knowledge_point": p["knowledge_point"], "relation_count": p["relation_count"]}
        for chapter, points in chapters.items()
        for p in points
        if p["relation_count"] >= 2
    ]
    return {
        "course": inputs["course"],
        "unknown": data.get("unknown", True),
        "chapter_count": len(chapters),
        "point_count": sum(len(points) for points in chapters.values()),
        "chapters": [
            {"chapter": chapter, "points": points} for chapter, points in chapters.items()
        ],
        "potential_difficult_points": difficult,
    }


__all__ = ["run", "execute_skill"]
