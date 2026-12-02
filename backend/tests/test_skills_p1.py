from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from app.agents.registry import registry
from app.main import app
from app.skills.evaluator import skill_evaluator
from app.skills.executor import SkillExecutor, SkillRun, ToolEvidence
from app.skills.loader import skill_loader
from app.skills.planner import skill_planner
from app.skills.registry import skills_registry
from app.tools.base import ToolResult
from app.tools.permissions import tool_permission_manager
from app.tools.registry import tool_registry

CONCEPT_INPUT = {"concept": "边际成本"}
VALID_CONCEPT_RESULT = {
    "definition": "边际成本是每增加一单位产量所增加的总成本。",
    "boundaries": ["短期产能不变时适用", "长期所有要素可调整时不直接适用"],
    "confusions": ["平均成本是总成本除以产量，不等于边际成本"],
}


def _loaded() -> None:
    registry.load()
    skills_registry.load()


def _concept_skill():
    return skills_registry.get("concept_explanation")[0]


async def _async_run_tool(name: str, args: dict) -> ToolResult:
    tool = tool_registry.get(name)
    try:
        return ToolResult(ok=True, result=await tool.handler(args))
    except Exception as exc:  # noqa: BLE001
        return ToolResult(ok=False, error=f"{type(exc).__name__}: {exc}")


def test_registry_schema_is_complete_and_audit_is_clean() -> None:
    _loaded()
    stats = skills_registry.stats()
    assert stats["total"] == 57
    names: list[str] = []
    for skill in skills_registry.for_agent("alex") + skills_registry.for_agent(
        "mia"
    ) + skills_registry.for_agent("ethan"):
        if skill.name in names:
            continue
        names.append(skill.name)
    ids = set()
    for name in names:
        skill = skills_registry.get(name)[0]
        assert skill.id and skill.id not in ids
        ids.add(skill.id)
        assert skill.version
        assert skill.description
        assert skill.input_schema and skill.output_schema
        assert skill.quality_rules, skill.name
    assert skills_registry.audit()["issues"] == []


def test_discovery_returns_reason_and_ignores_irrelevant_query() -> None:
    _loaded()
    profile = registry.get("alex")
    matches = skills_registry.match(profile, "请解释什么是边际成本，并说明适用边界", 3)
    assert matches and matches[0].skill.name == "concept_explanation"
    assert matches[0].reason
    assert matches[0].matched_terms
    assert any(
        item["reason"] for item in (match.to_payload() for match in matches)
    )

    irrelevant = skills_registry.match(profile, "今天午饭吃什么", 3)
    assert irrelevant == []


def test_loader_returns_full_methodology_and_contract() -> None:
    _loaded()
    loaded = skill_loader.load(registry.get("alex"), "concept_explanation")
    assert len(loaded.steps) >= 4
    assert loaded.checks
    assert loaded.output_fields == ["definition", "boundaries", "confusions"]
    assert loaded.required_fields == loaded.output_fields
    assert loaded.quality_rules
    assert loaded.required_tools == []
    payload = loaded.to_payload()
    assert payload["status"] == "methodology_ready"
    assert payload["evaluation_contract"]["required_fields"] == loaded.required_fields


def test_planner_combines_skills_in_dependency_order() -> None:
    _loaded()
    plan = skill_planner.plan(
        registry.get("alex"),
        "请解释什么是边际成本，检查论证逻辑是否成立，并核验数据是否真实",
    )
    assert plan.should_use_skills is True
    assert len(plan.steps) >= 2
    categories = [step.category for step in plan.steps]
    assert len(categories) == len(set(categories))
    orders = [step.order for step in plan.steps]
    assert orders == sorted(orders)
    assert plan.missing_inputs


def test_planner_does_not_force_skill_for_unrelated_task() -> None:
    _loaded()
    plan = skill_planner.plan(registry.get("alex"), "今天午饭吃什么")
    assert plan.should_use_skills is False
    assert plan.steps == []
    assert plan.notes


def test_executor_methodology_only_is_not_success() -> None:
    _loaded()
    executor = SkillExecutor()
    run = asyncio.run(executor.execute(registry.get("alex"), "concept_explanation", CONCEPT_INPUT))
    payload = run.to_payload()
    assert run.status == "methodology_ready"
    assert payload["status"] == "methodology_ready"
    assert payload["executed_tools"] == []
    assert payload["note"]


def test_executor_really_drives_tool() -> None:
    _loaded()
    executor = SkillExecutor()
    run = asyncio.run(
        executor.execute(
            registry.get("alex"),
            "concept_explanation",
            CONCEPT_INPUT,
            run_tool=_async_run_tool,
            tool_plan=[{"tool": "calculator", "arguments": {"expression": "1200*3"}}],
        )
    )
    assert run.status == "tools_completed"
    assert run.executed_tools == ["calculator"]
    assert run.evidence and run.evidence[0].ok
    assert run.evidence[0].result["value"] == 3600


def test_executor_reports_tool_failure() -> None:
    _loaded()
    executor = SkillExecutor()
    run = asyncio.run(
        executor.execute(
            registry.get("alex"),
            "concept_explanation",
            CONCEPT_INPUT,
            run_tool=_async_run_tool,
            tool_plan=[{"tool": "calculator", "arguments": {"expression": "1/0"}}],
        )
    )
    assert run.status == "tools_failed"
    assert run.error


def test_evaluator_passes_valid_structured_result() -> None:
    _loaded()
    evaluation = skill_evaluator.evaluate(_concept_skill(), VALID_CONCEPT_RESULT)
    assert evaluation.status == "passed"
    assert evaluation.issues == []
    assert evaluation.evidence_ok is True


def test_evaluator_rejects_missing_and_low_quality_fields() -> None:
    _loaded()
    empty = skill_evaluator.evaluate(_concept_skill(), {})
    assert empty.status == "incomplete"

    missing = skill_evaluator.evaluate(_concept_skill(), {"definition": ""})
    assert missing.status == "failed"
    assert any(issue.kind == "required_field" for issue in missing.issues)

    short = skill_evaluator.evaluate(
        _concept_skill(),
        {"definition": "很短", "boundaries": [], "confusions": []},
    )
    assert short.status == "failed"
    fields = {issue.field for issue in short.issues}
    assert "definition" in fields and "boundaries" in fields


def test_evaluator_requires_real_tool_evidence() -> None:
    _loaded()
    skill = _concept_skill().model_copy(update={"required_tools": ["calculator"]})
    without_evidence = skill_evaluator.evaluate(skill, VALID_CONCEPT_RESULT)
    assert without_evidence.status == "incomplete"
    assert any(issue.kind == "tool_evidence" for issue in without_evidence.issues)

    run = SkillRun(
        skill=skill.name,
        status="tools_completed",
        executed_tools=["calculator"],
        evidence=[ToolEvidence(tool="calculator", ok=True, result={"value": 1})],
    )
    with_evidence = skill_evaluator.evaluate(skill, VALID_CONCEPT_RESULT, run=run)
    assert with_evidence.status == "passed"


def test_use_skill_tool_loads_then_validates_result() -> None:
    _loaded()
    tool = tool_permission_manager.tools_for(registry.get("alex"))["use_skill"]

    loaded = asyncio.run(
        tool.handler({"skill": "concept_explanation", "input": CONCEPT_INPUT})
    )
    assert loaded["status"] == "methodology_ready"
    assert loaded["steps"]

    invalid = asyncio.run(
        tool.handler(
            {
                "skill": "concept_explanation",
                "input": CONCEPT_INPUT,
                "result": {"definition": "太短"},
            }
        )
    )
    assert invalid["status"] == "failed"
    assert invalid["evaluation"]["issues"]

    passed = asyncio.run(
        tool.handler(
            {
                "skill": "concept_explanation",
                "input": CONCEPT_INPUT,
                "result": VALID_CONCEPT_RESULT,
            }
        )
    )
    assert passed["status"] == "passed"
    assert passed["evaluation"]["status"] == "passed"


def test_skills_api_exposes_plan_loader_and_evaluation() -> None:
    with TestClient(app) as client:
        audit = client.get("/api/skills/audit")
        assert audit.status_code == 200
        assert audit.json()["issues"] == []

        plan = client.get(
            "/api/skills/plan",
            params={"agent_id": "alex", "query": "解释边际成本并检查论证逻辑"},
        )
        assert plan.status_code == 200
        assert plan.json()["should_use_skills"] is True

        loaded = client.get(
            "/api/skills/concept_explanation", params={"agent_id": "alex"}
        )
        assert loaded.status_code == 200
        assert loaded.json()["status"] == "methodology_ready"

        invalid = client.post(
            "/api/skills/concept_explanation/evaluate",
            json={
                "agent_id": "alex",
                "input": CONCEPT_INPUT,
                "result": {"definition": "太短"},
            },
        )
        assert invalid.status_code == 200
        assert invalid.json()["evaluation"]["status"] == "failed"

        passed = client.post(
            "/api/skills/concept_explanation/evaluate",
            json={
                "agent_id": "alex",
                "input": CONCEPT_INPUT,
                "result": VALID_CONCEPT_RESULT,
            },
        )
        assert passed.status_code == 200
        assert passed.json()["evaluation"]["status"] == "passed"
