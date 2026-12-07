from __future__ import annotations

import pytest

from app.services import teaching_planner
from app.services.teaching_planner import (
    DIAGNOSIS_STATES,
    PlanningInput,
    diagnose_prerequisites,
    plan_teaching,
    safe_plan_teaching,
    select_agents,
)


def _prereq(
    *,
    point_id: str = "kp-p1",
    name: str = "先修概念",
    course_id: str = "course-prereq",
    status: str = "approved",
) -> dict:
    return {
        "id": "link-1",
        "relation_type": "prerequisite",
        "status": status,
        "confidence": 0.9,
        "point": {"id": point_id, "name": name, "course_id": course_id},
    }


def _evidence(verdict: str, confidence: float) -> dict:
    return {
        "points": [
            {
                "knowledge_point_id": "kp-p1",
                "knowledge_point_name": "先修概念",
                "verdict": verdict,
                "confidence": confidence,
                "evidence_count": 2,
                "correct_count": 1 if verdict == "mastery_evidence" else 0,
                "incorrect_count": 2 if verdict == "struggling" else 0,
            }
        ],
        "overall_verdict": verdict,
    }


def _input(question: str, **kwargs) -> PlanningInput:
    payload = {"question": question, "participants": ["alex", "mia", "ethan"]}
    payload.update(kwargs)
    return PlanningInput(**payload)


@pytest.mark.parametrize(
    ("evidence", "enrolled", "candidates", "expected"),
    [
        ("mastery", ["course-prereq"], None, "sufficient"),
        ("none", ["course-prereq"], None, "insufficient_evidence"),
        ("struggling", ["course-prereq"], None, "struggling"),
        ("none", [], None, "missing"),
        ("none", [], "candidate", "unverified_relation"),
        ("none", None, None, "unknown"),
    ],
)
def test_prerequisite_diagnosis_six_states(evidence, enrolled, candidates, expected):
    items = []
    if evidence == "mastery":
        items = _evidence("mastery_evidence", 0.91)["points"]
    elif evidence == "struggling":
        items = _evidence("struggling", 0.8)["points"]

    if candidates == "candidate":
        payload = _input(
            "解释导数的几何意义",
            prerequisites=[],
            candidate_prerequisites=[_prereq(status="candidate")],
            evidence_summary={"points": items},
            enrolled_course_ids=enrolled,
        )
    else:
        payload = _input(
            "解释导数的几何意义",
            prerequisites=[_prereq()],
            evidence_summary={"points": items},
            enrolled_course_ids=enrolled,
        )

    diagnosis = diagnose_prerequisites(payload)
    assert len(diagnosis) == 1
    assert diagnosis[0]["point_id"] == "kp-p1"
    assert diagnosis[0]["diagnosis"] == expected


def test_missing_does_not_imply_not_mastered():
    payload = _input(
        "解释导数的几何意义",
        prerequisites=[_prereq()],
        evidence_summary={"points": []},
        enrolled_course_ids=None,
    )
    diagnosis = diagnose_prerequisites(payload)
    assert diagnosis[0]["diagnosis"] == "unknown"
    assert "不输出掌握判断" in diagnosis[0]["reason"]


def test_low_confidence_mastery_is_not_sufficient():
    payload = _input(
        "解释导数的几何意义",
        prerequisites=[_prereq()],
        evidence_summary=_evidence("mastery_evidence", 0.6),
        enrolled_course_ids=["course-prereq"],
    )
    assert diagnose_prerequisites(payload)[0]["diagnosis"] == "insufficient_evidence"


def test_diagnosis_states_registry():
    assert len(DIAGNOSIS_STATES) == 6


def test_single_explanation_has_primary_and_reviewer():
    plan = plan_teaching(
        _input("解释需求与需求量的区别", knowledge_points=[{"id": "kp-1"}])
    )
    assert [item["agent_id"] for item in plan.agents] == ["alex", "mia"]
    assert plan.agents[0]["role"] == "primary_explainer"
    assert plan.agents[0]["focus"]


def test_prerequisite_gap_preserves_diagnosis_with_collaboration():
    plan = plan_teaching(
        _input(
            "解释需求与需求量的区别",
            knowledge_points=[{"id": "kp-1"}],
            prerequisites=[_prereq()],
            evidence_summary=_evidence("struggling", 0.8),
            enrolled_course_ids=["course-prereq"],
        )
    )
    assert [item["agent_id"] for item in plan.agents] == ["alex", "mia"]
    assert plan.collaborate
    assert "prerequisite_mentioned" in plan.quality_checks
    assert plan.synthesis["required"] is True
    assert plan.synthesis["agent_id"] == "alex"


def test_only_two_agents_for_non_three_agent_types():
    plan = plan_teaching(
        _input(
            "解释需求与需求量的区别，能举反例吗",
            knowledge_points=[
                {"id": "kp-1", "misconceptions": ["把需求变化当成需求量变化"]}
            ],
            prerequisites=[_prereq()],
            evidence_summary=_evidence("struggling", 0.8),
            enrolled_course_ids=["course-prereq"],
        )
    )
    assert len(plan.agents) == 2


def test_argumentation_can_use_three_agents():
    plan = plan_teaching(
        _input("综合应用两个理论来看，是否应该提高最低工资，请论证")
    )
    assert [item["agent_id"] for item in plan.agents] == ["alex", "ethan", "mia"]


def test_case_application_prefers_mia_and_checker():
    plan = plan_teaching(_input("分析这个企业消费者行为案例"))
    assert [item["agent_id"] for item in plan.agents] == ["mia", 'ethan', 'alex']
    assert plan.synthesis["agent_id"] == 'alex'


def test_hint_first_mia_leads_with_collaboration():
    plan = plan_teaching(
        _input(
            "解释需求与需求量的区别",
            knowledge_points=[{"id": "kp-1"}],
            preference={"style": "hint_first"},
        )
    )
    assert [item["agent_id"] for item in plan.agents] == ["mia", "alex"]
    assert plan.preference_applied["first_round"] == "hint_only"
    assert plan.strategies[0] == "socratic_guidance"


def test_hint_first_allows_distinct_speakers_when_deep():
    plan = plan_teaching(
        _input("严格证明中值定理", preference={"style": "hint_first"})
    )
    assert [item["agent_id"] for item in plan.agents] == ["mia", 'ethan']


def test_plan_never_selects_non_participants():
    plan = plan_teaching(
        PlanningInput(
            question="分析这个企业消费者行为案例",
            participants=["alex"],
        )
    )
    assert [item["agent_id"] for item in plan.agents] == ["alex"]


def test_select_agents_returns_empty_without_candidates():
    assert (
        select_agents(
            problem_type="concept_explanation",
            depth="basic",
            participants=[],
            style="auto",
            prerequisite_issues=False,
            needs_retrieval=False,
            user_challenge=False,
            has_misconceptions=False,
        )
        == []
    )


def test_tools_are_suggestions_per_agent():
    plan = plan_teaching(
        _input(
            "计算 2x+3=7 里的 x 等于多少",
            knowledge_points=[{"id": "kp-1"}],
            prerequisites=[_prereq()],
            evidence_summary=_evidence("struggling", 0.8),
            enrolled_course_ids=["course-prereq"],
        )
    )
    assert plan.tools["alex"] == ["calculator"]
    assert plan.tools['mia'] == ['learning_evidence_query']
    assert set(plan.tools) <= {item["agent_id"] for item in plan.agents}


def test_quality_checks_follow_plan():
    code_plan = plan_teaching(
        _input("用 Python 实现二分查找并解释运行结果")
    )
    assert "artifact_required" in code_plan.quality_checks
    assert "prerequisite_mentioned" not in code_plan.quality_checks
    assert code_plan.quality_checks[-1] == "no_hallucination"

    basic_plan = plan_teaching(
        _input("解释需求与需求量的区别", knowledge_points=[{"id": "kp-1"}])
    )
    assert "depth_match" not in basic_plan.quality_checks
    assert "no_duplicate" in basic_plan.quality_checks
    assert "knowledge_citation" in basic_plan.quality_checks


def test_local_learning_diagnosis_has_owner_with_conditional_synthesis():
    plan = plan_teaching(_input("我为什么总错，这一章哪里薄弱"))
    assert plan.problem_type == "learning_diagnosis"
    assert [item["agent_id"] for item in plan.agents][0] == "mia"
    assert plan.synthesis["required"] is True
    assert plan.synthesis["agent_id"] == "mia"


def test_safe_plan_falls_back_when_planner_raises(monkeypatch):
    def _boom(*args, **kwargs):
        raise RuntimeError("rule engine broken")

    monkeypatch.setattr(teaching_planner, "plan_teaching", _boom)
    plan = safe_plan_teaching(_input("解释需求与需求量的区别"))
    assert plan.fallback is True
    assert plan.scheduler_fallback is True
    assert "planner_fallback" in plan.warnings
    assert [item["agent_id"] for item in plan.agents] == ["alex", "mia"]
    assert plan.strategies == ["conceptual_explanation"]


def test_plan_serializes_diagnosis_and_agents():
    plan = plan_teaching(
        _input(
            "解释需求与需求量的区别",
            knowledge_points=[{"id": "kp-1"}],
            prerequisites=[_prereq()],
            evidence_summary=_evidence("struggling", 0.8),
            enrolled_course_ids=["course-prereq"],
        )
    )
    payload = plan.to_dict()
    assert payload["prerequisite_diagnosis"][0]["diagnosis"] == "struggling"
    assert payload["agents"][0]["agent_id"] == "alex"
    assert payload["tools"]["alex"] == ["knowledge_retrieval"]
    assert payload["synthesis"]["required"] is True
