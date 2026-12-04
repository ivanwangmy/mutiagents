"""测试用例 Schema 与强校验。

用例字段与 ``docs/AGENT_EVALUATION_SPEC.md`` 一致；任何字段缺失或取值越界都视为
非法用例，Harness 必须拒绝执行，不得用默认值兜底，否则评测分数不可比较。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from app.services.teaching_planner import AGENT_IDS, DEPTHS, PROBLEM_TYPES, STRATEGIES

# 类别 → (case_id 前缀, 第一阶段最少用例数)；后续扩展只增不减。
CATEGORIES: dict[str, tuple[str, int]] = {
    "课程知识教学": ("KT", 15),
    "动态教学策略": ("DS", 10),
    "教学材料生成": ("TM", 8),
    "先修知识与知识关联": ("PK", 10),
    "个性化教学与错误诊断": ("PD", 7),
    "多 Agent 协作与连续学习": ("CO", 6),
    "Agent 成长与回归": ("GR", 4),
}

REQUIRED_FIELDS = (
    "case_id",
    "category",
    "course_profile",
    "context",
    "user_input",
    "expected_problem_type",
    "expected_strategies",
    "expected_prerequisites",
    "expected_knowledge_points",
    "expected_agents",
    "expected_artifacts",
    "expected_answer_points",
    "forbidden_behaviors",
    "scoring_rubric",
    "difficulty",
    "source",
    "tags",
    "actual_output",
    "actual_plan",
    "tool_trace",
    "scores",
    "failure_labels",
    "review_status",
)

SCENES = ("discussion", "classroom", "design")
CONTEXT_KEYS = (
    "scene",
    "participants",
    "preference",
    "student_evidence",
    "ppt_page",
    "prior_messages",
    "setup",
)
ARTIFACTS = (
    "explanation",
    "formula",
    "diagram",
    "code",
    "exercise",
    "table",
    "summary",
    "example",
)
# 独立模型评价的 7 个维度；每个用例的 rubric 只能使用其中一部分，权重合计 100。
RUBRIC_DIMENSIONS = (
    "knowledge_accuracy",
    "teaching_value",
    "teaching_fit",
    "logic_integrity",
    "role_distinction",
    "prerequisite_recognition",
    "clarity",
)
DIFFICULTIES = ("basic", "intermediate", "advanced")
SOURCES = ("manual", "seed", "derived")
REVIEW_STATUSES = ("pending", "approved", "rejected")
PREFERENCE_STYLES = (
    "auto",
    "concept_first",
    "with_examples",
    "with_graphs",
    "with_cases",
    "with_code",
    "step_by_step",
    "hint_first",
    "full_answer",
)

CASE_ID_PATTERN = re.compile(r"^(?P<prefix>[A-Z]{2})-(?P<seq>\d{3})$")


class InvalidCaseError(ValueError):
    """用例非法；错误信息包含文件与 case_id，便于直接定位。"""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("用例不合法：" + "；".join(errors))


def _is_str_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _check_str_list(
    case: dict[str, Any], field: str, *, allow_empty: bool, errors: list[str]
) -> None:
    value = case.get(field)
    if not _is_str_list(value):
        errors.append(f"{field} 必须是字符串数组")
        return
    if not allow_empty and not value:
        errors.append(f"{field} 不能为空")
        return
    if any(not item.strip() for item in value):
        errors.append(f"{field} 不能包含空字符串")


def _validate_context(case: dict[str, Any], errors: list[str]) -> None:
    context = case.get("context")
    if not isinstance(context, dict):
        errors.append("context 必须是对象")
        return
    unknown = sorted(set(context) - set(CONTEXT_KEYS))
    if unknown:
        errors.append(f"context 存在未定义字段：{', '.join(unknown)}")
    scene = context.get("scene")
    if scene not in SCENES:
        errors.append(f"context.scene 必须是 {SCENES} 之一")
    participants = context.get("participants")
    if participants is None:
        errors.append("context.participants 缺失")
    elif not _is_str_list(participants) or not participants:
        errors.append("context.participants 必须是非空字符串数组")
    else:
        invalid = [item for item in participants if item not in AGENT_IDS]
        if invalid:
            errors.append(f"context.participants 含未注册 Agent：{invalid}")
        if len(set(participants)) != len(participants):
            errors.append("context.participants 不能重复")
    preference = context.get("preference")
    if preference is not None:
        if not isinstance(preference, dict):
            errors.append("context.preference 必须是对象或 null")
        elif preference.get("style") not in PREFERENCE_STYLES:
            errors.append("context.preference.style 不是受支持的偏好")
    evidence = context.get("student_evidence")
    if evidence is not None and not isinstance(evidence, list):
        errors.append("context.student_evidence 必须是数组")
    ppt_page = context.get("ppt_page")
    if ppt_page is not None and not isinstance(ppt_page, int):
        errors.append("context.ppt_page 必须是整数或 null")
    prior = context.get("prior_messages")
    if prior is not None and not _is_str_list(prior):
        errors.append("context.prior_messages 必须是字符串数组")
    setup = context.get("setup")
    if setup is not None and not isinstance(setup, dict):
        errors.append("context.setup 必须是对象")
    if scene == "classroom" and ppt_page is None:
        errors.append("课堂场景必须提供 context.ppt_page，禁止空造 PPT 上下文")


def _validate_rubric(case: dict[str, Any], errors: list[str]) -> None:
    rubric = case.get("scoring_rubric")
    if not isinstance(rubric, dict) or not rubric:
        errors.append("scoring_rubric 必须是非空对象")
        return
    unknown = sorted(set(rubric) - set(RUBRIC_DIMENSIONS))
    if unknown:
        errors.append(f"scoring_rubric 含未定义维度：{', '.join(unknown)}")
    total = 0
    for name, weight in rubric.items():
        if not isinstance(weight, int) or isinstance(weight, bool) or weight <= 0:
            errors.append(f"scoring_rubric.{name} 必须是正整数")
            continue
        total += weight
    if total != 100:
        errors.append(f"scoring_rubric 权重合计必须为 100，当前 {total}")


def validate_case(case: Any) -> list[str]:
    """返回错误列表；空列表表示用例合法。"""
    if not isinstance(case, dict):
        return ["用例必须是 JSON 对象"]
    errors: list[str] = []
    missing = [field for field in REQUIRED_FIELDS if field not in case]
    if missing:
        errors.append(f"缺少必需字段：{', '.join(missing)}")
        return errors

    case_id = case.get("case_id")
    category = case.get("category")
    if not isinstance(case_id, str) or not CASE_ID_PATTERN.match(case_id):
        errors.append("case_id 必须形如 KT-001")
        case_id = ""
    if category not in CATEGORIES:
        errors.append(f"category 必须是 {tuple(CATEGORIES)} 之一")
    elif case_id:
        prefix = CATEGORIES[category][0]
        actual = CASE_ID_PATTERN.match(case_id)["prefix"]
        if actual != prefix:
            errors.append(f"case_id 前缀 {actual} 与类别 {category} 不匹配")

    profile = case.get("course_profile")
    if not isinstance(profile, dict):
        errors.append("course_profile 必须是对象")
    elif not isinstance(profile.get("course"), str) or not profile["course"].strip():
        errors.append("course_profile.course 不能为空")

    _validate_context(case, errors)

    question = case.get("user_input")
    if not isinstance(question, str) or not question.strip():
        errors.append("user_input 不能为空")
    problem_type = case.get("expected_problem_type")
    if problem_type not in PROBLEM_TYPES:
        errors.append("expected_problem_type 不在 Planner 支持的问题类型内")
    _check_str_list(case, "expected_strategies", allow_empty=False, errors=errors)
    for name in case.get("expected_strategies") or []:
        if name not in STRATEGIES:
            errors.append(f"expected_strategies 含未定义策略：{name}")
    _check_str_list(case, "expected_prerequisites", allow_empty=True, errors=errors)
    _check_str_list(case, "expected_knowledge_points", allow_empty=True, errors=errors)
    _check_str_list(case, "expected_agents", allow_empty=False, errors=errors)
    for agent_id in case.get("expected_agents") or []:
        if agent_id not in AGENT_IDS:
            errors.append(f"expected_agents 含未注册 Agent：{agent_id}")
    _check_str_list(case, "expected_artifacts", allow_empty=True, errors=errors)
    for artifact in case.get("expected_artifacts") or []:
        if artifact not in ARTIFACTS:
            errors.append(f"expected_artifacts 含未定义产出：{artifact}")
    _check_str_list(case, "expected_answer_points", allow_empty=False, errors=errors)
    _check_str_list(case, "forbidden_behaviors", allow_empty=False, errors=errors)

    _validate_rubric(case, errors)

    if case.get("difficulty") not in DIFFICULTIES:
        errors.append(f"difficulty 必须是 {DIFFICULTIES} 之一")
    if case.get("source") not in SOURCES:
        errors.append(f"source 必须是 {SOURCES} 之一")
    _check_str_list(case, "tags", allow_empty=False, errors=errors)

    actual_output = case.get("actual_output")
    if actual_output is not None and not isinstance(actual_output, str):
        errors.append("actual_output 必须是字符串或 null")
    actual_plan = case.get("actual_plan")
    if actual_plan is not None and not isinstance(actual_plan, dict):
        errors.append("actual_plan 必须是对象或 null")
    if not isinstance(case.get("tool_trace"), list):
        errors.append("tool_trace 必须是数组")
    scores = case.get("scores")
    if scores is not None and not isinstance(scores, dict):
        errors.append("scores 必须是对象或 null")
    _check_str_list(case, "failure_labels", allow_empty=True, errors=errors)
    if case.get("review_status") not in REVIEW_STATUSES:
        errors.append(f"review_status 必须是 {REVIEW_STATUSES} 之一")

    # 可选字段：可机器判定的禁用表述；为空时该规则转人工抽检，不得自动判通过。
    if "forbidden_keywords" in case:
        _check_str_list(case, "forbidden_keywords", allow_empty=True, errors=errors)

    # 深度与难度并非同一维度，但深度必须是 Planner 支持值，避免期望值不可判定。
    expected_depth = case.get("expected_depth")
    if expected_depth is not None and expected_depth not in DEPTHS:
        errors.append(f"expected_depth 必须是 {DEPTHS} 之一")
    return errors


def assert_valid_case(case: Any, *, origin: str = "") -> None:
    errors = validate_case(case)
    if errors:
        if origin:
            errors = [f"{origin}：{error}" for error in errors]
        raise InvalidCaseError(errors)


def dump_case(case: dict[str, Any]) -> str:
    """稳定的 JSON 文本，用于版本哈希与文档生成。"""
    return json.dumps(case, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def load_case_file(path: str | Path) -> list[dict[str, Any]]:
    path = Path(path)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:  # pragma: no cover - 报错路径
        raise InvalidCaseError([f"{path.name}：JSON 解析失败 {exc}"]) from exc
    if not isinstance(payload, list):
        raise InvalidCaseError([f"{path.name}：文件根节点必须是数组"])
    for index, case in enumerate(payload, start=1):
        assert_valid_case(case, origin=f"{path.name} 第 {index} 条")
    return payload
