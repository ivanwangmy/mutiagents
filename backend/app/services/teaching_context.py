"""教学上下文装配：课程、培养方案、知识点关系、学情证据、PPT、偏好与经验。

与 ``ClassroomContext`` 的关系：课堂 PPT 快照作为 ``ppt`` 字段复用，不重复实现。
装配遵循最小必要原则：只读取当前用户有权访问的课程与学情，未审核知识点/关系
不进入上下文；识别不到知识点时返回空列表并标记，不猜测。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Course,
    CourseMember,
    CurriculumCourse,
    CurriculumVersion,
    KnowledgePoint,
    LearnerPreference,
    User,
)
from app.services import (
    course_profile_service,
    knowledge_graph_service,
    learning_evidence_service,
)
from app.services.classroom_context import ClassroomContext
from app.security.roles import STUDENT
from app.security.timeutil import utcnow

MAX_POINTS = 3
MAX_RELATIONS = 5
MAX_EVIDENCE_ITEMS = 20
MAX_EXPERIENCES = 3
MAX_PPT_TEXT = 1200

# 培养方案课程类别 → 中文表述；仅用于渲染已登记事实，未登记时明确说明缺失。
# 措辞与培养方案原文保持一致（原文写作“专业核心课程”），避免与资料冲突。
CATEGORY_LABELS = {
    "specialty_required": "专业核心课程（必修）",
    "specialty_elective": "专业选修课程",
    "discipline_basic": "学科基础课程",
    "public_basic": "公共基础课程",
    "practice": "实践环节",
}

PREFERENCE_LABELS = {
    "auto": "自动选择",
    "concept_first": "先讲概念",
    "with_examples": "结合例题",
    "with_graphs": "结合图形",
    "with_cases": "结合案例",
    "with_code": "结合代码",
    "step_by_step": "逐步推导",
    "hint_first": "先给提示",
    "full_answer": "直接给完整答案",
}


@dataclass(slots=True)
class TeachingContext:
    user_id: str
    user_role: str
    scene: str
    conversation_id: str
    task_id: str | None = None
    course: dict | None = None
    curriculum: dict | None = None
    profile: dict | None = None
    chapter: dict | None = None
    knowledge_points: list[dict] = field(default_factory=list)
    prerequisites: list[dict] = field(default_factory=list)
    successors: list[dict] = field(default_factory=list)
    related: list[dict] = field(default_factory=list)
    # 未审核关系只作候选提示，不参与确定性诊断。
    candidate_relations: list[dict] = field(default_factory=list)
    # 学生已修读课程；None 表示无法确认，用于区分 missing / unknown。
    enrolled_course_ids: list[str] | None = None
    student_id: str | None = None
    evidence: list[dict] = field(default_factory=list)
    evidence_summary: dict = field(default_factory=dict)
    evidence_window_days: int = learning_evidence_service.EVIDENCE_WINDOW_DAYS
    ppt: dict | None = None
    preference: dict = field(default_factory=dict)
    experiences: list[dict] = field(default_factory=list)
    assembled_at: str = ""
    context_version: str = ""
    limits: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "user_id": self.user_id,
            "user_role": self.user_role,
            "scene": self.scene,
            "conversation_id": self.conversation_id,
            "task_id": self.task_id,
            "course": self.course,
            "curriculum": self.curriculum,
            "profile": self.profile,
            "chapter": self.chapter,
            "knowledge_points": self.knowledge_points,
            "prerequisites": self.prerequisites,
            "successors": self.successors,
            "related": self.related,
            "candidate_relations": self.candidate_relations,
            "enrolled_course_ids": self.enrolled_course_ids,
            "student_id": self.student_id,
            "evidence": self.evidence,
            "evidence_summary": self.evidence_summary,
            "evidence_window_days": self.evidence_window_days,
            "ppt": self.ppt,
            "preference": self.preference,
            "experiences": self.experiences,
            "assembled_at": self.assembled_at,
            "context_version": self.context_version,
            "limits": self.limits,
            "warnings": self.warnings,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TeachingContext":
        return cls(
            user_id=str(data.get("user_id") or ""),
            user_role=str(data.get("user_role") or ""),
            scene=str(data.get("scene") or ""),
            conversation_id=str(data.get("conversation_id") or ""),
            task_id=data.get("task_id"),
            course=data.get("course"),
            curriculum=data.get("curriculum"),
            profile=data.get("profile"),
            chapter=data.get("chapter"),
            knowledge_points=list(data.get("knowledge_points") or []),
            prerequisites=list(data.get("prerequisites") or []),
            successors=list(data.get("successors") or []),
            related=list(data.get("related") or []),
            candidate_relations=list(data.get("candidate_relations") or []),
            enrolled_course_ids=(
                list(data["enrolled_course_ids"])
                if data.get("enrolled_course_ids") is not None
                else None
            ),
            student_id=data.get("student_id"),
            evidence=list(data.get("evidence") or []),
            evidence_summary=dict(data.get("evidence_summary") or {}),
            evidence_window_days=int(data.get("evidence_window_days") or 180),
            ppt=data.get("ppt"),
            preference=dict(data.get("preference") or {}),
            experiences=list(data.get("experiences") or []),
            assembled_at=str(data.get("assembled_at") or ""),
            context_version=str(data.get("context_version") or ""),
            limits=dict(data.get("limits") or {}),
            warnings=list(data.get("warnings") or []),
        )


def _context_version(
    ctx: TeachingContext, point_ids: list[str], evidence_ids: list[str]
) -> str:
    slide = (ctx.ppt or {}).get("current_slide_index") if ctx.ppt else None
    raw = "|".join(
        [
            str((ctx.course or {}).get("id") or ""),
            str((ctx.curriculum or {}).get("version_id") or ""),
            ",".join(point_ids),
            ",".join(evidence_ids),
            str(slide or ""),
            ctx.user_id,
        ]
    )
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


async def _resolve_points(
    db: AsyncSession,
    *,
    user: User,
    query: str,
    course_id: str | None,
) -> tuple[list[dict], list[str]]:
    warnings: list[str] = []
    if not query.strip():
        return [], ["question_empty"]
    # 延迟导入：knowledge_search 依赖工具注册表，避免服务层循环导入。
    from app.services.knowledge_search import KnowledgeSearchError, search_knowledge

    try:
        found = await search_knowledge(
            db,
            user=user,
            query=query[:300],
            mode="hybrid",
            top_k=MAX_POINTS,
            course_id=course_id,
        )
    except KnowledgeSearchError:
        return [], ["knowledge_search_rejected"]
    points: list[dict] = []
    seen: set[str] = set()
    for hit in found.get("results", []):
        point = hit.get("knowledge_point") or {}
        point_id = point.get("id")
        if not point_id or point_id in seen:
            continue
        seen.add(point_id)
        row = await db.get(KnowledgePoint, point_id)
        if row is None or row.status != "approved":
            continue
        chapter = hit.get("chapter") or {}
        points.append(
            {
                "id": row.id,
                "name": row.name,
                "course_id": row.course_id,
                "curriculum_course_id": row.curriculum_course_id,
                "chapter_id": row.chapter_id,
                "chapter_title": chapter.get("title"),
                "source_id": row.source_id,
                "source_page": row.source_page,
                "status": row.status,
                "difficulty": row.difficulty,
                "importance": row.importance,
                "cognitive_level": row.cognitive_level,
                "definition": row.definition,
                "misconceptions": list(row.misconceptions or [])[:3],
            }
        )
    if not points:
        warnings.append("knowledge_points_unidentified")
    return points[:MAX_POINTS], warnings


async def _resolve_relations(
    db: AsyncSession, point_ids: list[str]
) -> tuple[list[dict], list[dict], list[dict], list[dict], int]:
    prerequisites: list[dict] = []
    successors: list[dict] = []
    related: list[dict] = []
    candidates: list[dict] = []
    dropped = 0
    for point_id in point_ids[:MAX_POINTS]:
        # 一次查询同时取回已审核与未审核关系：未审核只进候选，不作事实。
        graph = await knowledge_graph_service.get_point_relations(
            db, point_id=point_id, approved_only=False, limit=MAX_RELATIONS
        )
        for name, bucket in (
            ("prerequisites", prerequisites),
            ("successors", successors),
            ("related", related),
        ):
            for item in graph.get(name, []):
                payload = dict(item)
                payload["base_point_id"] = point_id
                if payload.get("status") != "approved":
                    if len(candidates) < MAX_RELATIONS:
                        candidates.append(payload)
                    continue
                if len(bucket) >= MAX_RELATIONS:
                    dropped += 1
                    continue
                bucket.append(payload)
    return prerequisites, successors, related, candidates, dropped


async def _resolve_enrollments(
    db: AsyncSession, student_id: str | None
) -> list[str] | None:
    """学生已加入的课程；无学生主体时返回 None，表示无法确认修读记录。"""
    if not student_id:
        return None
    rows = await db.execute(
        select(CourseMember.course_id).where(
            CourseMember.user_id == student_id,
            CourseMember.left_at.is_(None),
        )
    )
    return [row[0] for row in rows.all()]


async def _resolve_preference(
    db: AsyncSession, *, user_id: str, course_id: str | None
) -> dict:
    conditions = [LearnerPreference.user_id == user_id]
    if course_id:
        conditions.append(
            or_(
                LearnerPreference.course_id == course_id,
                LearnerPreference.course_id.is_(None),
            )
        )
    else:
        conditions.append(LearnerPreference.course_id.is_(None))
    rows = list(
        (
            await db.execute(
                select(LearnerPreference)
                .where(*conditions)
                .order_by(LearnerPreference.course_id.desc())
            )
        )
        .scalars()
        .all()
    )
    row = next((item for item in rows if item.course_id), rows[0] if rows else None)
    if row is None:
        return {"style": "auto", "label": PREFERENCE_LABELS["auto"], "preferences": {}}
    return {
        "style": row.style,
        "label": PREFERENCE_LABELS.get(row.style, row.style),
        "preferences": dict(row.preferences or {}),
        "source": "explicit",
        "course_id": row.course_id,
    }


async def _resolve_experiences(
    db: AsyncSession,
    *,
    school_id: str,
    course_id: str | None,
    point_ids: list[str],
) -> list[dict]:
    from app.services.teaching_experience_service import retrieve_for_context

    return await retrieve_for_context(
        db,
        school_id=school_id,
        course_id=course_id,
        point_ids=point_ids,
        limit=MAX_EXPERIENCES,
    )


async def build_teaching_context(
    db: AsyncSession,
    *,
    user: User,
    conversation: Any,
    question: str,
    classroom_ctx: ClassroomContext | None = None,
    subject_student_id: str | None = None,
    task_id: str | None = None,
) -> TeachingContext:
    warnings: list[str] = []
    course_id = getattr(conversation, "course_id", None)
    course = await db.get(Course, course_id) if course_id else None
    if course is not None and course.deleted_at is not None:
        course = None
    if course is None:
        warnings.append("course_context_missing")

    curriculum = None
    if course is not None and course.curriculum_version_id:
        version = await db.get(CurriculumVersion, course.curriculum_version_id)
        if version is not None and version.status == "published" and version.deleted_at is None:
            curriculum = {
                "version_id": version.id,
                "version_code": version.version_code,
                "title": version.title,
                "status": version.status,
                "published_at": (
                    version.published_at.isoformat() if version.published_at else None
                ),
            }
        else:
            warnings.append("curriculum_not_published")

    profile_payload = None
    if course is not None:
        profile = await course_profile_service.find_profile_for_course(db, course=course)
        if profile is not None:
            curriculum_course = await db.get(
                CurriculumCourse, profile.curriculum_course_id
            )
            version = await db.get(CurriculumVersion, profile.curriculum_version_id)
            profile_payload = course_profile_service.profile_payload(
                profile,
                curriculum_course=curriculum_course,
                version=version,
                course=course,
            )
            warnings.extend(
                item
                for item in profile_payload.get("warnings", [])
                if item not in warnings
            )
        else:
            warnings.append("course_profile_missing")

    scene = "classroom" if getattr(conversation, "classroom_session_id", None) else "discussion"
    if getattr(conversation, "purpose", None) == "design":
        scene = "design"

    query = question
    if classroom_ctx is not None and classroom_ctx.current_slide:
        slide = classroom_ctx.current_slide
        slide_text = " ".join(
            str(slide.get(key) or "") for key in ("title", "text")
        ).strip()
        if slide_text:
            query = f"{slide_text[:MAX_PPT_TEXT]} {question}".strip()

    points, point_warnings = await _resolve_points(
        db, user=user, query=query, course_id=course.id if course else None
    )
    warnings.extend(point_warnings)
    point_ids = [item["id"] for item in points]

    prerequisites, successors, related, candidate_relations, dropped = (
        await _resolve_relations(db, point_ids)
    )
    if dropped:
        warnings.append(f"relations_truncated:{dropped}")

    student_id: str | None = None
    if user.role == STUDENT:
        student_id = user.id
    elif subject_student_id and subject_student_id != user.id:
        allowed = await learning_evidence_service.access_allowed(
            db,
            actor=user,
            student_id=subject_student_id,
            course_id=course.id if course else "",
        )
        student_id = subject_student_id if allowed else None
        if not allowed:
            warnings.append("student_evidence_forbidden")

    evidence_bundle: dict[str, Any] = {
        "evidence": [],
        "summary": {
            "points": [],
            "overall_verdict": "no_evidence",
            "overall_label": learning_evidence_service.VERDICT_LABELS["no_evidence"],
            "limitations": [],
        },
    }
    if student_id and course is not None:
        evidence_bundle = await learning_evidence_service.collect_evidence(
            db,
            student_id=student_id,
            course_id=course.id,
            point_ids=point_ids or None,
            refresh=True,
        )
        # 先修知识点可能属于其他课程：按知识点归属课程补充证据，仍受同一权限约束。
        prereq_by_course: dict[str, list[str]] = {}
        for item in prerequisites:
            point = item.get("point") or {}
            prereq_course_id = point.get("course_id")
            if prereq_course_id and prereq_course_id != course.id and point.get("id"):
                prereq_by_course.setdefault(prereq_course_id, []).append(point["id"])
        extra_items: list[dict] = []
        extra_points: list[dict] = []
        seen_evidence = {str(item.get("id")) for item in evidence_bundle["evidence"]}
        for prereq_course_id, ids in prereq_by_course.items():
            try:
                bundle = await learning_evidence_service.collect_evidence(
                    db,
                    student_id=student_id,
                    course_id=prereq_course_id,
                    point_ids=ids,
                    refresh=True,
                )
            except Exception:
                warnings.append(f"prerequisite_evidence_unavailable:{prereq_course_id}")
                continue
            extra_points.extend(bundle["summary"].get("points", []))
            for item in bundle.get("evidence", []):
                if str(item.get("id")) not in seen_evidence:
                    seen_evidence.add(str(item.get("id")))
                    extra_items.append(item)
        if extra_points or extra_items:
            priority = {
                "struggling": 5,
                "mastery_evidence": 4,
                "insufficient_evidence": 3,
                "contacted_only": 2,
                "no_evidence": 1,
            }
            points_summary = (
                evidence_bundle["summary"].get("points", []) + extra_points
            )
            points_summary.sort(key=lambda item: item.get("confidence") or 0, reverse=True)
            overall = max(
                points_summary,
                key=lambda item: priority.get(item.get("verdict"), 0),
            )["verdict"]
            evidence_bundle = {
                "evidence": evidence_bundle["evidence"] + extra_items,
                "summary": {
                    **evidence_bundle["summary"],
                    "points": points_summary,
                    "overall_verdict": overall,
                    "overall_label": learning_evidence_service.VERDICT_LABELS[overall],
                },
            }
    elif not student_id:
        warnings.append("student_evidence_not_loaded")

    enrolled_course_ids = await _resolve_enrollments(db, student_id)

    preference = await _resolve_preference(db, user_id=user.id, course_id=course.id if course else None)
    experiences = await _resolve_experiences(
        db,
        school_id=user.school_id,
        course_id=course.id if course else None,
        point_ids=point_ids,
    )

    ctx = TeachingContext(
        user_id=user.id,
        user_role=user.role,
        scene=scene,
        conversation_id=getattr(conversation, "id", ""),
        task_id=task_id,
        course=(
            {
                "id": course.id,
                "name": course.name,
                "term": course.term,
                "teacher_id": course.teacher_id,
                "class_name": course.class_name,
                "major_id": course.major_id,
                "curriculum_course_id": course.curriculum_course_id,
            }
            if course is not None
            else None
        ),
        curriculum=curriculum,
        profile=profile_payload,
        chapter=(
            {
                "id": points[0].get("chapter_id"),
                "title": points[0].get("chapter_title"),
            }
            if points
            else None
        ),
        knowledge_points=points,
        prerequisites=prerequisites,
        successors=successors,
        related=related,
        candidate_relations=candidate_relations,
        enrolled_course_ids=enrolled_course_ids,
        student_id=student_id,
        evidence=evidence_bundle["evidence"][:MAX_EVIDENCE_ITEMS],
        evidence_summary=evidence_bundle["summary"],
        ppt=classroom_ctx.to_dict() if classroom_ctx is not None else None,
        preference=preference,
        experiences=experiences,
        assembled_at=utcnow().isoformat(),
        limits={
            "max_points": MAX_POINTS,
            "max_relations_per_type": MAX_RELATIONS,
            "max_evidence_items": MAX_EVIDENCE_ITEMS,
            "max_experiences": MAX_EXPERIENCES,
            "dropped_relations": dropped,
            "ppt_included": classroom_ctx is not None,
        },
        warnings=warnings,
    )
    ctx.context_version = _context_version(
        ctx,
        point_ids,
        [str(item.get("id")) for item in ctx.evidence if item.get("id")],
    )
    return ctx


def _common_lines(ctx: TeachingContext) -> list[str]:
    lines: list[str] = ["【教学上下文（后端装配，来自真实课程数据）】"]
    if ctx.course:
        lines.append(
            f"当前课程：{ctx.course.get('name')}（{ctx.course.get('term') or '学期未标注'}，"
            f"{ctx.course.get('class_name') or '班级未标注'}）"
        )
    else:
        lines.append("当前课程：未绑定（不要假设具体课程知识点）")
    if ctx.curriculum:
        lines.append(
            f"培养方案：{ctx.curriculum.get('title')}（版本 {ctx.curriculum.get('version_code')}）"
        )
    if ctx.profile:
        facts: list[str] = []
        category = str(ctx.profile.get("curriculum_category") or "")
        if category:
            facts.append(f"课程性质：{CATEGORY_LABELS.get(category, category)}")
        if ctx.profile.get("curriculum_credits") is not None:
            facts.append(f"学分：{ctx.profile['curriculum_credits']}")
        if ctx.profile.get("curriculum_total_hours") is not None:
            facts.append(f"总学时：{ctx.profile['curriculum_total_hours']}")
        if ctx.profile.get("curriculum_suggested_term"):
            facts.append(f"建议修读学期：{ctx.profile['curriculum_suggested_term']}")
        if facts:
            lines.append("培养方案事实（可直接引用）：" + "，".join(facts))
        else:
            lines.append("培养方案事实：课程性质/学分/学时未登记，不得推测。")
    if ctx.knowledge_points:
        names = "、".join(item["name"] for item in ctx.knowledge_points)
        lines.append(f"已识别知识点：{names}")
    else:
        lines.append("已识别知识点：无（知识库未匹配到可追溯知识点，不要编造）")
    if ctx.evidence_summary.get("points"):
        for item in ctx.evidence_summary["points"][:MAX_POINTS]:
            lines.append(
                f"学情证据：{item.get('knowledge_point_name') or item['knowledge_point_id']} — "
                f"{item.get('verdict_label')}（置信度 {item.get('confidence')}，"
                f"证据 {item.get('evidence_count')} 条）"
            )
    elif ctx.student_id:
        lines.append("学情证据：暂无（不能据此判断已掌握或未掌握）")
    if ctx.preference:
        lines.append(f"教学偏好：{ctx.preference.get('label')}")
    if ctx.ppt:
        lines.append(
            f"课件：{ctx.ppt.get('presentation_title') or '未命名'}，"
            f"当前第 {ctx.ppt.get('current_slide_index')} 页"
        )
    if ctx.warnings:
        lines.append(f"上下文警告：{'、'.join(ctx.warnings)}")
    return lines


def render_for_agent(ctx: TeachingContext, agent_id: str) -> str:
    """按 Agent 差异化渲染，避免把全部上下文无差别塞给每个 Agent。"""
    lines = _common_lines(ctx)
    profile = ctx.profile or {}
    if agent_id == "alex":
        lines.append("")
        lines.append("【Alex 专用：概念与推导】")
        for point in ctx.knowledge_points:
            definition = point.get("definition") or "（知识库未提供定义）"
            source = point.get("source_page")
            lines.append(
                f"- {point['name']}：{definition}"
                + (f"（来源第 {source} 页）" if source else "")
            )
        if ctx.prerequisites:
            lines.append("已审核先修知识（仅知识点层面，不是培养方案先修课程）：")
            for item in ctx.prerequisites:
                point = item.get("point") or {}
                lines.append(
                    f"- {point.get('name')}（{item.get('relation_type')}，"
                    f"证据：{(item.get('evidence') or '无')[:80]}）"
                )
        else:
            lines.append("本次自动上下文未匹配先修知识点关系；不代表课程关系表或整个资料库无记录，不要虚构先修链。")
        if ctx.ppt:
            lines.append(f"课件当前页：第 {ctx.ppt.get('current_slide_index')} 页")
    elif agent_id == "mia":
        lines.append("")
        lines.append("【Mia 专用：课程体系与学情】")
        if ctx.profile:
            lines.append(
                f"课程画像完整度：{ctx.profile.get('completeness')}（"
                f"{'可用' if not ctx.profile.get('limited_profile') else '不完整，需降级为通用策略'}）"
            )
            if ctx.profile.get("positioning"):
                lines.append(f"课程定位：{ctx.profile['positioning']}")
            if ctx.profile.get("key_points"):
                lines.append(f"教学重点：{'、'.join(ctx.profile['key_points'][:5])}")
        else:
            lines.append("课程画像：缺失，不要编造课程目标或评价方式。")
        relation_count = (
            len(ctx.prerequisites) + len(ctx.successors) + len(ctx.related)
        )
        lines.append(f"已审核知识关系：{relation_count} 条（未审核关系不可作为事实）")
        if ctx.student_id:
            for item in ctx.evidence_summary.get("points", [])[:MAX_POINTS]:
                lines.append(
                    f"- {item.get('knowledge_point_name')}：{item.get('verdict_label')}；"
                    f"答对 {item.get('correct_count')} 次，答错 {item.get('incorrect_count')} 次，"
                    f"提问 {item.get('question_count')} 次"
                )
        if ctx.experiences:
            lines.append("已验证教学经验：")
            for item in ctx.experiences:
                lines.append(f"- {item['title']}：{item['content'][:120]}")
        else:
            lines.append("教学经验：暂无已验证经验，不要声称有历史经验。")
    elif agent_id == "ethan":
        lines.append("")
        lines.append("【Ethan 专用：理解障碍与反例】")
        for point in ctx.knowledge_points:
            misconceptions = point.get("misconceptions") or []
            if misconceptions:
                lines.append(
                    f"- {point['name']} 常见误区：" + "；".join(str(x) for x in misconceptions)
                )
            if point.get("difficulty"):
                lines.append(f"- {point['name']} 难度标注：{point['difficulty']}/5")
        struggling = [
            item
            for item in ctx.evidence_summary.get("points", [])
            if item.get("verdict") == "struggling"
        ]
        if struggling:
            names = "、".join(
                str(item.get("knowledge_point_name")) for item in struggling
            )
            lines.append(f"学生可能卡点（有重复错误证据）：{names}")
        else:
            lines.append("学生卡点：暂无已验证的重复错误证据，不要假设学生不会。")
    lines.append("")
    lines.append(
        "使用约束：只使用上述后端数据；未审核关系、无证据学情和缺失画像必须如实说明。"
    )
    return "\n".join(lines)


def render_context_brief(ctx: TeachingContext) -> dict[str, Any]:
    """SSE / 前端可见摘要：只下发展示必要信息，不下发完整学情明细。"""
    return {
        "course_name": (ctx.course or {}).get("name"),
        "curriculum_version": (ctx.curriculum or {}).get("version_code"),
        "knowledge_points": [item["name"] for item in ctx.knowledge_points],
        "profile_completeness": (ctx.profile or {}).get("completeness"),
        "limited_profile": (ctx.profile or {}).get("limited_profile"),
        "ppt_page": (ctx.ppt or {}).get("current_slide_index") if ctx.ppt else None,
        "evidence_overall": ctx.evidence_summary.get("overall_verdict"),
        "warnings": list(ctx.warnings),
        "context_version": ctx.context_version,
    }
