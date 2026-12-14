"""教学计划规则引擎（Teaching Planner）。

Planner 不是 Agent：无独立人格、不直接面向用户、不生成教学正文。
本模块只做确定性规则决策：问题分类 → 教学目标 → 深度 → 策略组合 → 偏好覆盖，
输出结构化 ``TeachingPlan``。Agent 调度、先修诊断、工具与质量检查在后续阶段接入，
因此本模块不访问数据库、不调用模型，保证相同输入得到相同计划。
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.core.logging import get_logger
from app.agents.concise_policy import is_standalone_arithmetic, use_concise_mode
from app.agents.adaptive_routing import route_task, preferred_responder, ROUTING_VERSION
from app.security.timeutil import utcnow

logger = get_logger(__name__)

# 版本快照用：Planner 规则变更时同步更新，便于追溯与回滚。
PLANNER_VERSION = "r4.7"

PROBLEM_TYPES = (
    "learning_diagnosis",
    "review_practice",
    "ppt_classroom_question",
    "code_practice",
    "derivation_proof",
    "calculation",
    "graphical_analysis",
    "data_analysis",
    "case_analysis",
    "argumentation",
    "cross_course_transfer",
    "concept_explanation",
)

STRATEGIES = (
    "conceptual_explanation",
    "derivation_proof",
    "worked_example",
    "graphical_analysis",
    "case_based_learning",
    "code_experiment",
    "data_analysis",
    "socratic_guidance",
)

DEPTHS = ("intuitive", "basic", "deep", "transfer")
_DEPTH_ORDER = {name: index for index, name in enumerate(DEPTHS)}

PROBLEM_GOALS = {
    "concept_explanation": "understand",
    "ppt_classroom_question": "understand",
    "derivation_proof": "understand",
    "calculation": "apply",
    "graphical_analysis": "analyze",
    "case_analysis": "analyze",
    "code_practice": "apply",
    "data_analysis": "apply",
    "argumentation": "analyze",
    "cross_course_transfer": "transfer",
    "learning_diagnosis": "diagnose",
    "review_practice": "practice",
}

# 每个问题类型的天然策略组合：首位为主策略，最多保留 3 个。
BASE_STRATEGIES = {
    "concept_explanation": ("conceptual_explanation",),
    "ppt_classroom_question": ("conceptual_explanation",),
    "derivation_proof": ("derivation_proof", "conceptual_explanation"),
    "calculation": ("worked_example", "conceptual_explanation"),
    "graphical_analysis": ("graphical_analysis", "conceptual_explanation"),
    "case_analysis": ("case_based_learning", "socratic_guidance"),
    "code_practice": ("code_experiment", "worked_example"),
    "data_analysis": ("data_analysis", "worked_example"),
    "argumentation": ("socratic_guidance", "case_based_learning"),
    "cross_course_transfer": ("conceptual_explanation", "case_based_learning"),
    "learning_diagnosis": ("socratic_guidance", "worked_example"),
    "review_practice": ("socratic_guidance", "worked_example"),
}

# 用户显式偏好 → 需要前置的策略；full_answer 只放宽正文完整度，不改变策略。
PREFERENCE_STRATEGIES = {
    "concept_first": ("conceptual_explanation",),
    "with_examples": ("worked_example",),
    "with_graphs": ("graphical_analysis",),
    "with_cases": ("case_based_learning",),
    "with_code": ("code_experiment",),
    "step_by_step": ("derivation_proof", "socratic_guidance"),
    "hint_first": ("socratic_guidance",),
    "full_answer": (),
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

MAX_STRATEGIES = 3

DIAGNOSIS_STATES = (
    "sufficient",
    "insufficient_evidence",
    "struggling",
    "missing",
    "unverified_relation",
    "unknown",
)

# 需要「先补先修」的诊断；sufficient / unknown 不触发补讲。
_PREREQUISITE_GAP_STATES = {"struggling", "missing", "insufficient_evidence", "unverified_relation"}

AGENT_IDS = ("alex", "mia", "ethan")
# 只有这三类问题允许三人同时参与。
_THREE_AGENT_TYPES = {"argumentation", "case_analysis", "cross_course_transfer"}

_CHALLENGE_HINTS = ("质疑", "反例", "真的吗", "是否成立", "哪里不对", "不同意")

_AGENT_FOCUS = {
    "alex": {
        "concept_explanation": ("定义", "成立条件", "概念辨析"),
        "derivation_proof": ("推导步骤", "前提假设", "结论适用条件"),
        "calculation": ("解题步骤", "公式校验", "结果检查"),
        "graphical_analysis": ("坐标与斜率", "图形含义", "变化趋势"),
        "ppt_classroom_question": ("当页要点", "与知识点对应", "课堂结论"),
        "argumentation": ("理论依据", "论证结构", "反例回应"),
        "learning_diagnosis": ("知识核验", "概念纠错"),
        "review_practice": ("例题讲解", "关键步骤"),
        "case_analysis": ("理论框架", "分析维度"),
        "data_analysis": ("统计口径", "结论校验"),
        "code_practice": ("正确性校验", "边界条件"),
        "cross_course_transfer": ("概念对应", "理论一致性"),
    },
    "mia": {
        "concept_explanation": ("通俗解释", "知识点定位", "理解检查点"),
        "derivation_proof": ("分步拆解", "先修补齐", "知识来源"),
        "calculation": ("分步引导", "计算误区纠正", "练习路径"),
        "graphical_analysis": ("图表直观解释", "数据来源", "课程关联"),
        "ppt_classroom_question": ("当前页通俗讲解", "理解检查", "课程关联"),
        "argumentation": ("知识结构支撑", "易理解表述"),
        "learning_diagnosis": ("学情证据", "理解障碍识别", "学习建议"),
        "review_practice": ("复习路径", "可执行的学习方法"),
        "case_analysis": ("分析框架", "课程知识迁移"),
        "data_analysis": ("方法选择", "数据口径", "结论边界"),
        "code_practice": ("实现步骤", "调试路径"),
        "cross_course_transfer": ("跨课程关系", "迁移路径"),
    },
    "ethan": {
        "concept_explanation": ("理解障碍", "具体疑问", "反例"),
        "derivation_proof": ("推导卡点", "直观疑问"),
        "argumentation": ("观点质疑", "反例"),
        "case_analysis": ("学生视角疑问", "情境合理性"),
        "cross_course_transfer": ("跨学科类比", "迁移疑问"),
        "learning_diagnosis": ("学习者感受", "卡住的位置"),
    },
}

_AGENT_ROLE_REASONS = {
    ("alex", "primary_explainer"): "需要专业知识讲解与准确性把关",
    ("alex", "correctness_checker"): "需要校验推导与结论的正确性",
    ("mia", "learning_guide"): "需要通俗解释、分步引导与可执行的学习建议",
    ("mia", "knowledge_connector"): "需要结合真实课程上下文补充知识关系与理解检查点",
    ("ethan", "student_perspective"): "需要学生视角提出理解障碍与反例",
}

# 工具建议（真实权限仍由 tool_permission_manager 二次过滤）。
_ALEX_TOOLS = {
    "concept_explanation": ("knowledge_retrieval",),
    "ppt_classroom_question": ("knowledge_retrieval",),
    "derivation_proof": ("knowledge_retrieval", "calculator"),
    "calculation": ("calculator",),
    "graphical_analysis": ("data_visualization",),
    "argumentation": ("knowledge_retrieval",),
    "learning_diagnosis": ("knowledge_retrieval", "learning_analytics_query"),
    "review_practice": ("calculator",),
    "case_analysis": ("knowledge_retrieval",),
    "data_analysis": ("statistics",),
    "code_practice": ("python_sandbox",),
    "cross_course_transfer": ("knowledge_retrieval", "knowledge_graph_query"),
}

_MIA_TOOLS = {
    "concept_explanation": ("course_profile_query", "knowledge_graph_query"),
    "ppt_classroom_question": ("knowledge_graph_query",),
    "derivation_proof": ("knowledge_graph_query",),
    "calculation": ("learning_evidence_query",),
    "graphical_analysis": ("data_visualization",),
    "argumentation": ("major_knowledge_search",),
    "learning_diagnosis": ("learning_evidence_query", "learning_analytics_query"),
    "review_practice": ("learning_evidence_query", "knowledge_graph_query"),
    "case_analysis": ("major_knowledge_search", "course_profile_query"),
    "data_analysis": ("statistics", "course_profile_query"),
    "code_practice": ("python_sandbox",),
    "cross_course_transfer": ("knowledge_graph_query", "course_profile_query"),
}

# 问题分类关键词：按 PROBLEM_TYPES 顺序判定，命中即返回。
_DIAGNOSIS_HINTS = (
    "哪里不会",
    "哪不会",
    "为什么总错",
    "为什么总是错",
    "薄弱",
    "诊断",
    "学情",
    "反复错",
    "总是错",
    "老错",
    "混淆",
    "分不清",
    "掌握得怎么样",
    "学习困难",
    "卡住",
)
_REVIEW_HINTS = ("复习", "练习", "出题", "巩固", "刷题", "自测")
_PPT_HINTS = ("这页", "这一页", "本页", "当前页", "幻灯片", "这张ppt", "当前ppt")
_CODE_HINTS = (
    "代码",
    "编程",
    "写个程序",
    "实现",
    "运行结果",
    "报错",
    "traceback",
    "调试",
    "脚本",
    "语法",
)
_DERIVATION_HINTS = (
    "推导",
    "证明",
    "怎么推出",
    "怎么得来",
    "怎么得到",
    "矩阵求导",
    "严格证明",
    "证明过程",
)
_CALCULATION_HINTS = (
    "计算",
    "求解",
    "等于多少",
    "最优解",
    "求值",
    "算一下",
    "结果是多少",
    "怎么算",
)
_GRAPHICAL_HINTS = ("图形", "图像", "画图", "作图", "斜率")
_DATA_HINTS = (
    "数据分析",
    "统计方法",
    "统计分析",
    "回归分析",
    "回归模型",
    "回归结果",
    "回归系数",
    "线性回归",
    "做回归",
    "解读",
    "显著性",
    "描述统计",
    "统计检验",
    "信度",
    "效度",
)
# 只保留真正的案例/情境词；「企业」「消费者」单独出现多为概念问题，不再触发案例分类。
_CASE_HINTS = ("案例", "市场情境", "情境分析", "商业情境", "公司案例")
_ARGUMENT_HINTS = ("是否", "应该", "观点", "论证", "评价", "利弊", "优劣", "该不该")
_TRANSFER_HINTS = ("跨课程", "迁移", "两门课", "之间的联系")
_CONCEPT_HINTS = (
    "解释",
    "是什么",
    "为什么",
    "区别",
    "含义",
    "定义",
    "概念",
    "原理",
    "意义",
    "关系",
    "作用",
)

_TRANSFER_DEPTH_HINTS = ("综合应用", "综合运用", "融会贯通", "比较不同理论", "比较两种")
_DEEP_DEPTH_HINTS = ("推导", "证明", "深入", "严格", "本质")
_INTUITIVE_DEPTH_HINTS = ("通俗", "直观", "大白话", "简单说", "先讲概念", "入门", "浅显")

# 事实核验类问题与「只要提示」冲突：偏好保留，但必须在计划中标注。
_FACT_CHECK_HINTS = ("是否正确", "对不对", "对吗", "是否属实", "真的吗", "核实")

_SLIDE_PATTERN = re.compile(r"第\s*\d+\s*页")
_CROSS_COURSE_PATTERN = re.compile(r"[和与].{0,20}联系")


def _hit(text: str, hints: tuple[str, ...]) -> bool:
    return any(hint in text for hint in hints)


def _has_number(text: str) -> bool:
    return re.search(r"\d", text) is not None


@dataclass(slots=True)
class PlanningInput:
    """Planner 输入：教学上下文中与决策相关的字段 + 用户问题与参与者。"""

    question: str
    participants: list[str] = field(default_factory=list)
    preference: dict[str, Any] = field(default_factory=dict)
    knowledge_points: list[dict[str, Any]] = field(default_factory=list)
    evidence_summary: dict[str, Any] = field(default_factory=dict)
    profile: dict[str, Any] | None = None
    prerequisites: list[dict[str, Any]] = field(default_factory=list)
    candidate_prerequisites: list[dict[str, Any]] = field(default_factory=list)
    # None 表示无法确认修读记录；空列表表示确认未修读任何先修课程。
    enrolled_course_ids: list[str] | None = None
    course_names: list[str] = field(default_factory=list)
    scene: str = "discussion"
    ppt: dict[str, Any] | None = None


@dataclass(slots=True)
class TeachingPlan:
    plan_id: str
    problem_type: str
    teaching_goal: str
    depth: str
    knowledge_points: list[str] = field(default_factory=list)
    prerequisite_diagnosis: list[dict[str, Any]] = field(default_factory=list)
    strategies: list[str] = field(default_factory=list)
    agents: list[dict[str, Any]] = field(default_factory=list)
    tools: dict[str, list[str]] = field(default_factory=dict)
    quality_checks: list[str] = field(default_factory=list)
    synthesis: dict[str, Any] = field(
        default_factory=lambda: {"required": False, "agent_id": None, "reason": ""}
    )
    preference_applied: dict[str, Any] = field(default_factory=dict)
    # 规则未命中关键词时的分类兜底（仍可正常调度）。
    fallback: bool = False
    # Planner 自身异常、必须回退旧调度时为 True。
    scheduler_fallback: bool = False
    warnings: list[str] = field(default_factory=list)
    created_at: str = ""
    collaborate: bool = False
    task_category: str = "explanation"
    routing_reason: str = ""
    answer_style: str = "adaptive"

    @property
    def primary_strategy(self) -> str | None:
        return self.strategies[0] if self.strategies else None

    def to_dict(self) -> dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "problem_type": self.problem_type,
            "teaching_goal": self.teaching_goal,
            "depth": self.depth,
            "knowledge_points": list(self.knowledge_points),
            "prerequisite_diagnosis": list(self.prerequisite_diagnosis),
            "strategies": list(self.strategies),
            "agents": list(self.agents),
            "tools": {key: list(value) for key, value in self.tools.items()},
            "quality_checks": list(self.quality_checks),
            "synthesis": dict(self.synthesis),
            "preference_applied": dict(self.preference_applied),
            "fallback": self.fallback,
            "scheduler_fallback": self.scheduler_fallback,
            "warnings": list(self.warnings),
            "created_at": self.created_at,
            "collaborate": self.collaborate,
            "task_category": self.task_category,
            "routing_reason": self.routing_reason,
            "routing_version": ROUTING_VERSION,
            "answer_style": self.answer_style,
        }


def classify_problem_type(
    question: str,
    *,
    scene: str = "discussion",
    course_names: list[str] | None = None,
) -> tuple[str, bool]:
    """按确定性规则分类；返回 (problem_type, 是否为规则未命中的兜底)。"""
    text = (question or "").strip()
    if is_standalone_arithmetic(text):
        return "calculation", False
    names = [name for name in (course_names or []) if name and name in text]
    # 课程名本身可能包含「数据分析」「回归」等学科词，先剔除再匹配关键词，
    # 避免“商务数据分析的先修课程是什么”被课程名劫持成 data_analysis。
    scan = text
    for name in names:
        scan = scan.replace(name, "")
    lower_scan = scan.lower()

    if _hit(scan, _DIAGNOSIS_HINTS):
        return "learning_diagnosis", False
    if _hit(scan, _REVIEW_HINTS):
        return "review_practice", False
    if scene == "classroom" and (
        _hit(scan, _PPT_HINTS) or _SLIDE_PATTERN.search(scan)
    ):
        return "ppt_classroom_question", False
    if _hit(lower_scan, _CODE_HINTS):
        return "code_practice", False
    if _hit(scan, _DERIVATION_HINTS):
        return "derivation_proof", False
    if _has_number(scan) and _hit(scan, _CALCULATION_HINTS):
        return "calculation", False
    if (
        len(names) >= 2
        or _hit(scan, _TRANSFER_HINTS)
        or _CROSS_COURSE_PATTERN.search(scan)
    ):
        return "cross_course_transfer", False
    # 动作优先：只有图形操作/斜率类问题才算图形分析，避免「面积」「曲线」等
    # 主题词把概念题误判成图形分析。
    if _hit(scan, _GRAPHICAL_HINTS):
        return "graphical_analysis", False
    # 概念/辨析优先于数据分析与案例：带「是什么/为什么/区别」的问题即使
    # 出现「描述统计」「企业」等主题词，也先按概念解释处理。
    if _hit(scan, _CONCEPT_HINTS):
        return "concept_explanation", False
    if _hit(scan, _DATA_HINTS):
        return "data_analysis", False
    if _hit(scan, _ARGUMENT_HINTS):
        return "argumentation", False
    if _hit(scan, _CASE_HINTS):
        return "case_analysis", False
    return "concept_explanation", True


def _decide_depth(
    *,
    question: str,
    problem_type: str,
    style: str,
    evidence_summary: dict[str, Any],
    profile: dict[str, Any] | None,
    knowledge_points: list[dict[str, Any]],
) -> str:
    text = question or ""
    difficulty_points = [
        str(item) for item in ((profile or {}).get("difficult_points") or [])
    ]
    hit_difficult = any(name and name in text for name in difficulty_points)
    overall = str((evidence_summary or {}).get("overall_verdict") or "")

    if problem_type == "cross_course_transfer" or _hit(text, _TRANSFER_DEPTH_HINTS):
        return "transfer"
    if _hit(text, _DEEP_DEPTH_HINTS) or hit_difficult:
        return "deep"
    if _hit(text, _INTUITIVE_DEPTH_HINTS) or style == "concept_first":
        return "intuitive"
    # 只有「重复错误」这类真实缺口才降为直观讲解；缺证据不等于不会。
    if overall == "struggling" and knowledge_points:
        return "intuitive"
    return "basic"


def _teaching_goal(problem_type: str, depth: str) -> str:
    goal = PROBLEM_GOALS.get(problem_type, "understand")
    if problem_type in {"derivation_proof", "calculation"} and depth in {"deep", "transfer"}:
        return "apply"
    return goal


def _compose_strategies(problem_type: str, style: str) -> list[str]:
    """偏好策略前置；去重后最多保留 3 个，首位即主策略。"""
    preferred = list(PREFERENCE_STRATEGIES.get(style, ()))
    base = list(BASE_STRATEGIES.get(problem_type, ("conceptual_explanation",)))
    ordered: list[str] = []
    for name in [*preferred, *base]:
        if name in STRATEGIES and name not in ordered:
            ordered.append(name)
    return ordered[:MAX_STRATEGIES]


def _preference_block(style: str, *, conflict: bool) -> dict[str, Any]:
    return {
        "style": style,
        "label": PREFERENCE_LABELS.get(style, style),
        "strategies": list(PREFERENCE_STRATEGIES.get(style, ())),
        "conflict": conflict,
        # 「先给提示」时首轮只给提示；事实核验冲突时允许直接给结论。
        "first_round": "hint_only" if style == "hint_first" and not conflict else "full",
    }


def diagnose_prerequisites(data: PlanningInput) -> list[dict[str, Any]]:
    """先修知识诊断：只依据已审核关系、修读记录与知识点证据。

    ``enrolled_course_ids`` 为 None（无法确认修读记录）时不输出 missing；
    缺少证据一律不判定为「不会」。
    """
    evidence: dict[str, dict[str, Any]] = {}
    for item in (data.evidence_summary or {}).get("points") or []:
        point_id = item.get("knowledge_point_id")
        if point_id:
            evidence[str(point_id)] = item

    enrolled = data.enrolled_course_ids
    enrolled_set = set(enrolled) if enrolled is not None else None
    seen: set[str] = set()
    results: list[dict[str, Any]] = []

    pairs = [
        *(("approved", item) for item in data.prerequisites),
        *(("candidate", item) for item in data.candidate_prerequisites),
    ]
    for default_status, relation in pairs:
        point = relation.get("point") or {}
        point_id = str(point.get("id") or "")
        if not point_id or point_id in seen:
            continue
        seen.add(point_id)
        status = str(relation.get("status") or default_status)
        item = evidence.get(point_id) or {}
        verdict = str(item.get("verdict") or "no_evidence")
        confidence = float(item.get("confidence") or 0.0)
        count = int(item.get("evidence_count") or 0)
        course_id = str(point.get("course_id") or "")

        if status != "approved":
            diagnosis = "unverified_relation"
            reason = "关系未审核，只提示可能相关，不作诊断"
        elif verdict == "struggling":
            diagnosis = "struggling"
            reason = "存在重复错误证据，先补先修再讲目标"
        elif verdict == "mastery_evidence" and confidence >= 0.85:
            diagnosis = "sufficient"
            reason = "有高置信度正确证据，一句带过"
        elif verdict == "mastery_evidence":
            diagnosis = "insufficient_evidence"
            reason = "有正确证据但置信度不足，需简短确认理解"
        elif enrolled_set is None:
            diagnosis = "unknown"
            reason = "无法确认修读记录且无知识点证据，不输出掌握判断"
        elif course_id and course_id not in enrolled_set:
            diagnosis = "missing"
            reason = "未修读该先修课程且无知识点证据，需补齐先修路径"
        else:
            diagnosis = "insufficient_evidence"
            reason = "仅有修读记录，缺少知识点级证据，不判定已掌握"

        results.append(
            {
                "point_id": point_id,
                "point_name": point.get("name"),
                "course_id": course_id or None,
                "relation_id": relation.get("id"),
                "relation_status": status,
                "diagnosis": diagnosis,
                "confidence": round(confidence, 3),
                "evidence_count": count,
                "reason": reason,
            }
        )
    return results


def _focus_for(agent_id: str, problem_type: str) -> list[str]:
    return list(_AGENT_FOCUS.get(agent_id, {}).get(problem_type, ()))


def select_agents(
    *,
    problem_type: str,
    depth: str,
    participants: list[str],
    style: str,
    prerequisite_issues: bool,
    needs_retrieval: bool,
    user_challenge: bool,
    has_misconceptions: bool,
) -> list[dict[str, Any]]:
    """按问题类型与计划上下文动态选择 1–3 位参与者；不新增参与者。"""
    candidates = [item for item in participants if item in AGENT_IDS]
    if not candidates:
        return []

    picked: list[tuple[str, str]] = []

    def add(agent_id: str, role: str) -> None:
        if agent_id in candidates and all(agent_id != item[0] for item in picked):
            picked.append((agent_id, role))

    if style == "hint_first":
        add("mia", "learning_guide")
        if depth == "deep":
            add("ethan", "student_perspective")
    elif problem_type == "concept_explanation":
        add("alex", "primary_explainer")
        if prerequisite_issues or needs_retrieval:
            add("mia", "knowledge_connector")
        if user_challenge or has_misconceptions:
            add("ethan", "student_perspective")
    elif problem_type == "derivation_proof":
        add("alex", "primary_explainer")
        if prerequisite_issues:
            add("mia", "knowledge_connector")
        if depth == "deep":
            add("ethan", "student_perspective")
    elif problem_type == "calculation":
        add("alex", "primary_explainer")
        if prerequisite_issues:
            add("mia", "knowledge_connector")
    elif problem_type == "graphical_analysis":
        add("alex", "primary_explainer")
        if needs_retrieval:
            add("mia", "knowledge_connector")
    elif problem_type == "case_analysis":
        add("mia", "learning_guide")
        add("ethan", "student_perspective")
        if depth in {"deep", "transfer"}:
            add("alex", "correctness_checker")
    elif problem_type == "code_practice":
        add("mia", "learning_guide")
        if depth in {"deep", "transfer"}:
            add("alex", "correctness_checker")
    elif problem_type == "data_analysis":
        add("mia", "learning_guide")
        if depth in {"deep", "transfer"}:
            add("alex", "correctness_checker")
    elif problem_type == "argumentation":
        add("alex", "primary_explainer")
        add("ethan", "student_perspective")
        if depth == "transfer" or needs_retrieval:
            add("mia", "knowledge_connector")
    elif problem_type == "cross_course_transfer":
        add("mia", "learning_guide")
        if depth in {"deep", "transfer"}:
            add("alex", "correctness_checker")
        if user_challenge or depth == "transfer":
            add("ethan", "student_perspective")
    elif problem_type == "learning_diagnosis":
        add("mia", "learning_guide")
        if needs_retrieval:
            add("alex", "correctness_checker")
        if depth in {"deep", "transfer"}:
            add("ethan", "student_perspective")
    elif problem_type == "review_practice":
        add("mia", "learning_guide")
        if depth in {"deep", "transfer"}:
            add("alex", "correctness_checker")
    elif problem_type == "ppt_classroom_question":
        add("alex", "primary_explainer")
        if needs_retrieval:
            add("mia", "knowledge_connector")

    limit = 3 if problem_type in _THREE_AGENT_TYPES else 2
    if style == "hint_first":
        limit = min(limit, 2)
    picked = picked[:limit]
    if not picked:
        fallback_agent = candidates[0]
        picked = [
            (
                fallback_agent,
                "primary_explainer" if fallback_agent == "alex" else "learning_guide",
            )
        ]

    return [
        {
            "agent_id": agent_id,
            "role": role,
            "focus": _focus_for(agent_id, problem_type),
            "reason": _AGENT_ROLE_REASONS.get((agent_id, role))
            or "按教学计划参与本轮讨论",
        }
        for agent_id, role in picked
    ]


def _suggest_tools(
    agents: list[dict[str, Any]], problem_type: str
) -> dict[str, list[str]]:
    """只给建议，不越权；真实可用工具仍由权限管理器决定。"""
    tools: dict[str, list[str]] = {}
    for item in agents:
        agent_id = item["agent_id"]
        if agent_id == "alex":
            names = _ALEX_TOOLS.get(problem_type, ())
        elif agent_id == "mia":
            names = _MIA_TOOLS.get(problem_type, ())
        else:
            names = ()
        if names:
            tools[agent_id] = list(names)
    return tools


def _quality_checks(
    *,
    problem_type: str,
    strategies: list[str],
    agents: list[dict[str, Any]],
    diagnosis: list[dict[str, Any]],
    depth: str,
    style: str,
    has_points: bool,
) -> list[str]:
    checks: list[str] = []
    if has_points:
        checks.append("knowledge_citation")
    if any(item["diagnosis"] in {"struggling", "missing"} for item in diagnosis):
        checks.append("prerequisite_mentioned")
    if len(agents) >= 2:
        checks.append("no_duplicate")
    if set(strategies) & {"graphical_analysis", "code_experiment"}:
        checks.append("artifact_required")
    if depth in {"deep", "transfer"} or style != "auto":
        checks.append("depth_match")
    checks.append("no_hallucination")
    return checks


def _synthesis(problem_type: str, agents: list[dict[str, Any]]) -> dict[str, Any]:
    if len(agents) < 2:
        return {"required": False, "agent_id": None, "reason": ""}
    agent_ids = [item["agent_id"] for item in agents]
    if problem_type in {
        "concept_explanation",
        "derivation_proof",
        "calculation",
        "graphical_analysis",
        "ppt_classroom_question",
        "argumentation",
        "case_analysis",
    }:
        preferred = "alex"
    else:
        preferred = "mia"
    agent_id = preferred if preferred in agent_ids else agent_ids[0]
    return {
        "required": True,
        "agent_id": agent_id,
        "reason": "多人发言后需要统一收束，保留分歧与观点归属",
    }


def _plan_id(
    *, question: str, participants: list[str], style: str, point_ids: list[str], scene: str
) -> str:
    raw = "|".join(
        [
            (question or "").strip()[:200],
            ",".join(sorted(participants)),
            style,
            ",".join(point_ids),
            scene,
        ]
    )
    return "plan_" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def plan_teaching(data: PlanningInput, *, now: datetime | None = None) -> TeachingPlan:
    """生成结构化教学计划；纯函数，不访问数据库与模型。"""
    question = (data.question or "").strip()
    participants = [str(item) for item in (data.participants or [])]
    style = str((data.preference or {}).get("style") or "auto")
    if style not in PREFERENCE_LABELS:
        style = "auto"
    warnings: list[str] = []

    problem_type, rule_fallback = classify_problem_type(
        question, scene=data.scene, course_names=data.course_names
    )

    depth = _decide_depth(
        question=question,
        problem_type=problem_type,
        style=style,
        evidence_summary=data.evidence_summary,
        profile=data.profile,
        knowledge_points=data.knowledge_points,
    )
    if style == "concept_first" and _DEPTH_ORDER[depth] > _DEPTH_ORDER["basic"]:
        depth = "basic"
        warnings.append("preference_depth_capped")

    conflict = (_hit(question, _FACT_CHECK_HINTS) and style == "hint_first") or (
        style == "full_answer" and problem_type == "learning_diagnosis"
    )
    if conflict:
        warnings.append("preference_conflict")

    point_ids = [
        str(item.get("id")) for item in data.knowledge_points if item.get("id")
    ]
    if not point_ids:
        warnings.append("knowledge_points_unidentified")
    if data.profile is None:
        warnings.append("context_limited")
    elif data.profile.get("limited_profile"):
        warnings.append("course_profile_limited")

    diagnosis = diagnose_prerequisites(data)
    strategies = _compose_strategies(problem_type, style)
    agents = select_agents(
        problem_type=problem_type,
        depth=depth,
        participants=participants,
        style=style,
        prerequisite_issues=not is_standalone_arithmetic(question) and any(
            item["diagnosis"] in _PREREQUISITE_GAP_STATES for item in diagnosis
        ),
        needs_retrieval=not point_ids,
        user_challenge=_hit(question, _CHALLENGE_HINTS),
        has_misconceptions=any(item.get("misconceptions") for item in data.knowledge_points),
    )
    if not agents:
        warnings.append("no_agent_available")

    concise = use_concise_mode(question, style)
    route = route_task(question, style=style, course_names=data.course_names)
    preferred = 'mia' if style == 'hint_first' else preferred_responder(route.category)
    if route.collaborate and problem_type in _THREE_AGENT_TYPES and agents:
        preferred = agents[0]['agent_id']
    candidates = [item for item in participants if item in AGENT_IDS]
    owner = preferred if preferred in candidates else (candidates[0] if candidates else None)
    original = next((item for item in agents if item['agent_id'] == owner), None)
    original_agents = agents
    agents = [original or {
        'agent_id': owner,
        'role': 'learning_guide' if owner == 'mia' else 'primary_explainer',
        'focus': _focus_for(owner, problem_type), 'reason': route.reason,
    }] if owner else []
    if route.collaborate:
        limit = 3 if problem_type in _THREE_AGENT_TYPES else 2
        existing = {item['agent_id'] for item in agents}
        order = [item['agent_id'] for item in original_agents] + ['alex', 'mia', 'ethan']
        for candidate in order:
            if len(agents) >= limit:
                break
            if candidate in candidates and candidate not in existing:
                agents.append({'agent_id': candidate,
                               'role': 'correctness_checker' if candidate == 'alex' else 'knowledge_connector' if candidate == 'mia' else 'student_perspective',
                               'focus': _focus_for(candidate, problem_type),
                               'reason': '独立核验或补充不同视角，避免重复主答'})
                existing.add(candidate)
    if concise:
        for index, agent in enumerate(agents):
            agent['focus'] = ['直接回答用户所问内容'] if index == 0 else ['核验已有答案，仅在有实质纠错时发言，否则WAIT']
            agent['reason'] = '统一协作，主答与核验分工，避免重复发言'
        strategies = ['conceptual_explanation']
        depth = 'basic'

    created = now or utcnow()
    return TeachingPlan(
        plan_id=_plan_id(
            question=question,
            participants=participants,
            style=style,
            point_ids=point_ids,
            scene=data.scene,
        ),
        problem_type=problem_type,
        teaching_goal=_teaching_goal(problem_type, depth),
        depth=depth,
        knowledge_points=point_ids,
        prerequisite_diagnosis=diagnosis,
        strategies=strategies,
        agents=agents,
        tools=_suggest_tools(agents, problem_type),
        quality_checks=_quality_checks(
            problem_type=problem_type,
            strategies=strategies,
            agents=agents,
            diagnosis=[] if concise else diagnosis,
            depth=depth,
            style=style,
            has_points=bool(point_ids),
        ),
        synthesis=_synthesis(problem_type, agents),
        preference_applied=_preference_block(style, conflict=conflict),
        fallback=rule_fallback,
        warnings=warnings,
        created_at=created.isoformat(),
        collaborate=route.collaborate,
        task_category=route.category,
        routing_reason=route.reason,
        answer_style=route.answer_style,
    )


def safe_plan_teaching(
    data: PlanningInput, *, now: datetime | None = None
) -> TeachingPlan:
    """Planner 异常时回退：返回最小可用计划并标记 planner_fallback。

    回退计划的参与者顺序交给旧调度逻辑处理，不伪造 Agent 分工。
    """
    try:
        return plan_teaching(data, now=now)
    except Exception:  # noqa: BLE001 - Planner 失败不得阻断课堂
        logger.exception("教学计划生成失败，回退旧调度：participants=%s", data.participants)
        created = now or utcnow()
        fallback_style = str((data.preference or {}).get('style') or 'auto')
        route = route_task(data.question, style=fallback_style, course_names=data.course_names)
        candidates = [agent for agent in data.participants if agent in AGENT_IDS]
        if not route.collaborate and candidates:
            owner = 'mia' if fallback_style == 'hint_first' else preferred_responder(route.category)
            candidates = [owner if owner in candidates else candidates[0]]
        elif route.collaborate:
            candidates = candidates[:2]
        return TeachingPlan(
            plan_id=_plan_id(
                question=data.question,
                participants=[str(item) for item in data.participants],
                style="auto",
                point_ids=[],
                scene=data.scene,
            ),
            problem_type="concept_explanation",
            teaching_goal="understand",
            depth="basic",
            strategies=["conceptual_explanation"],
            agents=[
                {
                    "agent_id": agent_id,
                    "role": "participant",
                    "focus": [],
                    "reason": "Planner 回退：按原参与者顺序发言",
                }
                for agent_id in candidates
                if agent_id in AGENT_IDS
            ],
            fallback=True,
            scheduler_fallback=True,
            warnings=["planner_fallback"],
            created_at=created.isoformat(),
            collaborate=route.collaborate,
            task_category=route.category,
            routing_reason=route.reason,
            answer_style=route.answer_style,
            preference_applied=_preference_block(fallback_style if fallback_style in PREFERENCE_LABELS else 'auto', conflict=False),
        )
