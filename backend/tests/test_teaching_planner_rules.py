from __future__ import annotations

import pytest

from app.services.teaching_planner import (
    DEPTHS,
    MAX_STRATEGIES,
    PREFERENCE_LABELS,
    PROBLEM_TYPES,
    STRATEGIES,
    PlanningInput,
    classify_problem_type,
    plan_teaching,
)


def _input(question: str, **kwargs) -> PlanningInput:
    payload = {"question": question, "participants": ["alex", "mia", "ethan"]}
    payload.update(kwargs)
    return PlanningInput(**payload)


@pytest.mark.parametrize(
    ("question", "scene", "course_names", "expected"),
    [
        ("我为什么总错，这章到底哪里薄弱", "discussion", None, "learning_diagnosis"),
        ("帮我出几道练习巩固一下", "discussion", None, "review_practice"),
        ("这页 PPT 里的结论是怎么来的", "classroom", None, "ppt_classroom_question"),
        ("用 Python 实现二分查找并解释运行结果", "discussion", None, "code_practice"),
        ("推导 OLS 矩阵公式", "discussion", None, "derivation_proof"),
        ("计算 2x+3=7 里的 x 等于多少", "discussion", None, "calculation"),
        ("画出需求曲线并说明斜率含义", "discussion", None, "graphical_analysis"),
        ("如何选择合适的统计分析方法", "discussion", None, "data_analysis"),
        ("分析某企业消费者购买行为案例", "discussion", None, "case_analysis"),
        ("是否应该对碳排放征税，请论证利弊", "discussion", None, "argumentation"),
        (
            "微观经济学和计量经济学之间有什么联系",
            "discussion",
            ["微观经济学", "计量经济学"],
            "cross_course_transfer",
        ),
        ("解释导数的几何意义", "discussion", None, "concept_explanation"),
    ],
)
def test_classify_covers_12_problem_types(question, scene, course_names, expected):
    problem_type, fallback = classify_problem_type(
        question, scene=scene, course_names=course_names
    )
    assert problem_type == expected
    assert fallback is False


def test_problem_type_registry_matches_spec():
    assert len(PROBLEM_TYPES) == 12
    assert len(STRATEGIES) == 8
    assert DEPTHS == ("intuitive", "basic", "deep", "transfer")


def test_cross_course_detected_by_two_course_names():
    problem_type, _ = classify_problem_type(
        "把微观经济学的弹性理论用到市场营销课程里",
        course_names=["微观经济学", "市场营销"],
    )
    assert problem_type == "cross_course_transfer"


@pytest.mark.parametrize(
    ("question", "style", "expected_depth"),
    [
        ("用通俗的话解释导数", "auto", "intuitive"),
        ("解释需求与需求量的区别", "auto", "basic"),
        ("严格证明中值定理", "auto", "deep"),
        ("跨课程迁移：把弹性理论用到市场营销", "auto", "transfer"),
    ],
)
def test_depth_has_four_levels(question, style, expected_depth):
    plan = plan_teaching(_input(question, preference={"style": style}))
    assert plan.depth == expected_depth


def test_concept_first_caps_depth_at_basic():
    plan = plan_teaching(
        _input("严格证明中值定理", preference={"style": "concept_first"})
    )
    assert plan.depth == "basic"
    assert "preference_depth_capped" in plan.warnings
    assert plan.primary_strategy == "conceptual_explanation"


def test_preference_sets_leading_strategy():
    hint_plan = plan_teaching(
        _input("解释需求与需求量的区别", preference={"style": "hint_first"})
    )
    assert hint_plan.primary_strategy == "socratic_guidance"

    example_plan = plan_teaching(
        _input("解释需求与需求量的区别", preference={"style": "with_examples"})
    )
    assert example_plan.primary_strategy == "worked_example"

    code_plan = plan_teaching(
        _input("解释需求与需求量的区别", preference={"style": "with_code"})
    )
    assert code_plan.primary_strategy == "code_experiment"


def test_full_answer_keeps_strategy_unchanged():
    plan = plan_teaching(
        _input("解释需求与需求量的区别", preference={"style": "full_answer"})
    )
    assert plan.preference_applied["label"] == PREFERENCE_LABELS["full_answer"]
    assert plan.primary_strategy == "conceptual_explanation"
    assert plan.preference_applied["conflict"] is False


@pytest.mark.parametrize("problem_type", PROBLEM_TYPES)
@pytest.mark.parametrize("style", list(PREFERENCE_LABELS))
def test_strategy_combination_is_bounded_and_unique(problem_type, style):
    questions = {
        "learning_diagnosis": "我为什么总错，哪里薄弱",
        "review_practice": "帮我出几道练习巩固",
        "ppt_classroom_question": "这页 PPT 怎么理解",
        "code_practice": "用代码实现这个功能",
        "derivation_proof": "推导这个公式",
        "calculation": "计算 3+5 等于多少",
        "graphical_analysis": "画出曲线的斜率",
        "data_analysis": "这个回归结果怎么解读",
        "case_analysis": "分析这个企业案例",
        "argumentation": "是否应该这样做，请论证",
        "cross_course_transfer": "微观经济学和市场营销的联系",
        "concept_explanation": "解释这个概念的定义",
    }
    plan = plan_teaching(
        _input(
            questions[problem_type],
            preference={"style": style},
            scene="classroom" if problem_type == "ppt_classroom_question" else "discussion",
        )
    )
    assert plan.problem_type == problem_type
    assert 1 <= len(plan.strategies) <= MAX_STRATEGIES
    assert len(set(plan.strategies)) == len(plan.strategies)
    assert set(plan.strategies) <= set(STRATEGIES)


def test_goal_follows_problem_type():
    assert plan_teaching(_input("计算 1+1 等于多少")).teaching_goal == "apply"
    assert plan_teaching(_input("帮我出几道练习巩固")).teaching_goal == "practice"
    assert plan_teaching(_input("我为什么总错，哪里薄弱")).teaching_goal == "diagnose"
    assert (
        plan_teaching(_input("解释需求与需求量的区别")).teaching_goal == "understand"
    )


def test_derivation_goal_upgrades_to_apply_when_deep():
    plan = plan_teaching(_input("严格证明这个定理"))
    assert plan.depth == "deep"
    assert plan.teaching_goal == "apply"


def test_unmatched_question_falls_back_to_concept():
    plan = plan_teaching(_input("随便聊聊"))
    assert plan.problem_type == "concept_explanation"
    assert plan.fallback is True
    # 分类兜底不等于 Planner 失败，仍必须走计划调度。
    assert plan.scheduler_fallback is False
    assert plan.primary_strategy == "conceptual_explanation"


def test_preference_conflict_is_reported_not_dropped():
    plan = plan_teaching(
        _input("这个说法是否正确", preference={"style": "hint_first"})
    )
    assert plan.preference_applied["style"] == "hint_first"
    assert plan.preference_applied["conflict"] is True
    assert "preference_conflict" in plan.warnings
    assert plan.primary_strategy == "socratic_guidance"


def test_knowledge_points_and_warnings_are_carried():
    plan = plan_teaching(
        _input(
            "解释导数的几何意义",
            knowledge_points=[{"id": "kp-1", "name": "导数"}],
            profile={"limited_profile": True},
        )
    )
    assert plan.knowledge_points == ["kp-1"]
    assert "course_profile_limited" in plan.warnings
    assert "knowledge_points_unidentified" not in plan.warnings
    assert [item["agent_id"] for item in plan.agents] == ["alex", "mia"]
    assert plan.tools == {"alex": ["knowledge_retrieval"], "mia": ["course_profile_query", "knowledge_graph_query"]}
    assert plan.synthesis["required"] is True


def test_same_input_produces_stable_plan():
    payload = _input("解释导数的几何意义", knowledge_points=[{"id": "kp-1"}])
    first = plan_teaching(payload).to_dict()
    second = plan_teaching(payload).to_dict()
    first.pop("created_at")
    second.pop("created_at")
    assert first == second
    assert plan_teaching(payload).plan_id == plan_teaching(payload).plan_id


def test_empty_question_does_not_raise():
    plan = plan_teaching(PlanningInput(question="   ", participants=[]))
    assert plan.problem_type == "concept_explanation"
    assert plan.fallback is True
    assert plan.strategies
