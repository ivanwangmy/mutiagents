from __future__ import annotations

from app.agents.registry import registry
from app.skills.evaluator import skill_evaluator
from app.skills.executor import SkillRun, ToolEvidence
from app.skills.loader import skill_loader
from app.skills.planner import skill_planner
from app.skills.registry import skills_registry

RESEARCH_SKILLS = {
    "research_question_design",
    "literature_review",
    "research_method_selection",
    "research_design",
    "academic_writing",
    "citation_management",
    "research_quality_review",
}

MIA_NEW_SKILLS = {
    "learning_transfer",
    "misconception_detection",
    "discussion_moderation",
    "collaborative_synthesis",
    "knowledge_synthesis",
}

ETHAN_NEW_SKILLS = {
    "academic_debate",
    "viewpoint_challenge",
    "interdisciplinary_reasoning",
    "knowledge_synthesis",
}

VALID_REVIEW_RESULT = {
    "search_strategy": "academic_search 检索 large language model education，近五年，Crossref",
    "themes": ["教师角色变化", "学习效果与使用方式"],
    "agreements": ["使用方式比工具本身更影响效果"],
    "disagreements": ["对学习成绩的长期效应仍有分歧"],
    "gaps": ["缺少长期追踪与因果识别的研究"],
    "sources": ["10.1038/nature14539（Crossref 元数据）"],
    "conclusion": "现有研究支持有条件地提升学习效率，但长期效应证据不足",
}


def _loaded() -> None:
    registry.load()
    skills_registry.load()


def test_research_skills_are_scoped_to_alex() -> None:
    _loaded()
    alex = {skill.name for skill in skills_registry.for_agent("alex")}
    mia = {skill.name for skill in skills_registry.for_agent("mia")}
    ethan = {skill.name for skill in skills_registry.for_agent("ethan")}
    assert RESEARCH_SKILLS <= alex
    assert not (RESEARCH_SKILLS & mia)
    assert not (RESEARCH_SKILLS & ethan)


def test_discussion_and_transfer_skills_are_differentiated() -> None:
    _loaded()
    mia = {skill.name for skill in skills_registry.for_agent("mia")}
    ethan = {skill.name for skill in skills_registry.for_agent("ethan")}
    alex = {skill.name for skill in skills_registry.for_agent("alex")}

    assert MIA_NEW_SKILLS <= mia
    assert {"discussion_moderation", "misconception_detection"} <= mia
    assert ETHAN_NEW_SKILLS <= ethan
    assert "learning_transfer" not in ethan
    assert "academic_debate" in alex and "academic_debate" in ethan

    # 共享 Skill 合并授权，而不是重复注册
    synthesis = skills_registry.get("knowledge_synthesis")[0]
    assert set(synthesis.applicable_agents) == {"alex", "mia", "ethan"}


def test_research_question_skill_has_methodology_contract() -> None:
    _loaded()
    loaded = skill_loader.load(registry.get("alex"), "research_question_design")
    joined = "".join(loaded.steps)
    assert "可回答" in joined and "可行性" in joined
    assert loaded.required_tools == []
    assert loaded.output_fields == [
        "research_question",
        "scope",
        "sub_questions",
        "criteria",
        "feasibility_note",
    ]
    assert any("可行性" in rule.get("message", "") for rule in loaded.quality_rules)

    review = skill_loader.load(registry.get("alex"), "literature_review")
    assert review.required_tools == ["academic_search"]
    assert any("academic_search" in step for step in review.steps)


def test_literature_review_requires_real_search_evidence() -> None:
    _loaded()
    skill = skills_registry.get("literature_review")[0]
    without = skill_evaluator.evaluate(skill, VALID_REVIEW_RESULT)
    assert without.status == "incomplete"
    assert any(issue.kind == "tool_evidence" for issue in without.issues)

    run = SkillRun(
        skill=skill.name,
        status="tools_completed",
        executed_tools=["academic_search"],
        evidence=[ToolEvidence(tool="academic_search", ok=True, result={"count": 3})],
    )
    assert skill_evaluator.evaluate(skill, VALID_REVIEW_RESULT, run=run).status == "passed"

    shallow = skill_evaluator.evaluate(skill, {"search_strategy": "查了资料"}, run=run)
    assert shallow.status == "failed"
    fields = {issue.field for issue in shallow.issues}
    assert {"themes", "sources", "gaps"} <= fields


def test_planner_combines_research_skills_in_order() -> None:
    _loaded()
    plan = skill_planner.plan(
        registry.get("alex"),
        "帮我设计一个研究问题：AI 使用对学习成绩的影响，并选择合适的研究方法",
    )
    assert plan.should_use_skills is True
    names = {step.skill for step in plan.steps}
    assert "research_question_design" in names
    assert "research_method_selection" in names
    orders = [step.order for step in plan.steps]
    assert orders == sorted(orders)


def test_planner_matches_debate_skill_without_forcing_others() -> None:
    _loaded()
    plan = skill_planner.plan(
        registry.get("ethan"), "请就 AI 是否取代教师展开辩论，并质疑对方观点"
    )
    assert plan.should_use_skills is True
    names = {step.skill for step in plan.steps}
    assert "academic_debate" in names or "viewpoint_challenge" in names

    unrelated = skill_planner.plan(registry.get("ethan"), "今天午饭吃什么")
    assert unrelated.should_use_skills is False
