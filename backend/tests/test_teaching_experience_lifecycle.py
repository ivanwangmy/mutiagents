"""第五轮 S4：教学经验库结构化、生命周期与检索隔离测试。"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from app.agents.registry import registry
from app.models import TeachingExperience
from app.services import teaching_experience_service as service
from app.services.teaching_experience_service import ExperienceStateError
from tests.test_memory_layers import layer_env  # noqa: F401


def _run(coro):
    return asyncio.run(coro)


async def _create(factory, **kwargs):
    async with factory() as session:
        return await service.create_candidate(session, **kwargs)


def _base(layer_env: dict) -> dict:
    return {
        "school_id": layer_env["school_id"],
        "course_id": layer_env["course_id"],
        "knowledge_point_id": layer_env["p1"],
        "title": "先给图形再推导",
        "content": "先画出总需求曲线，再解释移动原因。",
        "problem_pattern": "学生能背定义但不会解释曲线移动",
        "possible_cause": "缺少图形与变量之间的对应",
        "trigger_conditions": ["曲线移动", "定义会背但不会用"],
        "recommended_strategies": ["graphical_analysis", "conceptual_explanation"],
        "recommended_agents": ["alex", "mia"],
        "verification_method": "同一知识点两次课堂用例，比较学生复述正确率",
        "evidence": "课堂记录：第一次提示后能复述，第二次独立完成",
        "confidence": 0.8,
        "scope": "knowledge_point",
        "version": "v1",
    }


def test_create_candidate_validates_scope_and_agent_whitelist(layer_env: dict) -> None:
    row = _run(_create(layer_env["session_factory"], **_base(layer_env)))
    assert row.status == "candidate"
    assert row.validation_count == 0
    assert row.recommended_strategies == [
        "graphical_analysis",
        "conceptual_explanation",
    ]
    assert row.recommended_agents == ["alex", "mia"]

    with pytest.raises(ValueError):
        _run(
            _create(
                layer_env["session_factory"],
                **{**_base(layer_env), "recommended_agents": ["alex", "unknown"]},
            )
        )
    with pytest.raises(ValueError):
        _run(
            _create(
                layer_env["session_factory"],
                **{
                    **_base(layer_env),
                    "scope": "course",
                    "course_id": None,
                    "knowledge_point_id": None,
                },
            )
        )


def test_validation_requires_method_evidence_and_human(layer_env: dict) -> None:
    factory = layer_env["session_factory"]
    missing_method = _run(
        _create(
            factory,
            **{**_base(layer_env), "verification_method": None},
        )
    )

    async def _validate(row_id: str):
        async with factory() as session:
            return await service.validate_experience(
                session, experience_id=row_id, reviewer_id=layer_env["teacher_id"]
            )

    with pytest.raises(ExperienceStateError):
        _run(_validate(missing_method.id))


def test_single_case_cannot_activate_experience(layer_env: dict) -> None:
    factory = layer_env["session_factory"]
    row = _run(_create(factory, **_base(layer_env)))

    async def _validate():
        async with factory() as session:
            return await service.validate_experience(
                session, experience_id=row.id, reviewer_id=layer_env["teacher_id"]
            )

    async def _record(case_id: str):
        async with factory() as session:
            return await service.record_validation(
                session,
                experience_id=row.id,
                case_id=case_id,
                passed=True,
                verified_by=layer_env["teacher_id"],
            )

    async def _promote():
        async with factory() as session:
            return await service.promote_to_active(
                session, experience_id=row.id, reviewer_id=layer_env["teacher_id"]
            )

    assert _run(_validate()).status == "validated"
    first = _run(_record("case-1"))
    assert first["created"] is True
    assert first["experience"]["validation_count"] == 1
    duplicate = _run(_record("case-1"))
    assert duplicate["created"] is False
    assert duplicate["experience"]["validation_count"] == 1

    with pytest.raises(ExperienceStateError):
        _run(_promote())

    second = _run(_record("case-2"))
    assert second["experience"]["validation_count"] == 2
    promoted = _run(_promote())
    assert promoted.status == "active"


def test_retrieve_only_active_unexpired_and_course_isolated(layer_env: dict) -> None:
    factory = layer_env["session_factory"]
    now = datetime.now(timezone.utc)

    async def _seed_rows():
        async with factory() as session:
            session.add_all(
                [
                    TeachingExperience(
                        school_id=layer_env["school_id"],
                        course_id=layer_env["course_id"],
                        knowledge_point_id=layer_env["p1"],
                        title="当前课程 active",
                        content="应被检索",
                        trigger_conditions=[],
                        recommended_strategies=[],
                        recommended_agents=[],
                        validation_count=2,
                        scope="knowledge_point",
                        version="v1",
                        evidence="两次用例",
                        confidence=0.9,
                        status="active",
                    ),
                    TeachingExperience(
                        school_id=layer_env["school_id"],
                        course_id=layer_env["course_id"],
                        knowledge_point_id=layer_env["p1"],
                        title="过期的 active",
                        content="不得检索",
                        trigger_conditions=[],
                        recommended_strategies=[],
                        recommended_agents=[],
                        validation_count=2,
                        scope="knowledge_point",
                        version="v1",
                        evidence="已过期",
                        confidence=0.9,
                        status="active",
                        expires_at=now - timedelta(days=1),
                    ),
                    TeachingExperience(
                        school_id=layer_env["school_id"],
                        course_id=layer_env["other_course_id"],
                        knowledge_point_id=None,
                        title="其他课程 active",
                        content="不得混入",
                        trigger_conditions=[],
                        recommended_strategies=[],
                        recommended_agents=[],
                        validation_count=2,
                        scope="course",
                        version="v1",
                        evidence="其他课程",
                        confidence=0.95,
                        status="active",
                    ),
                    TeachingExperience(
                        school_id=layer_env["school_id"],
                        course_id=layer_env["course_id"],
                        knowledge_point_id=layer_env["p1"],
                        title="已验证但未生效",
                        content="不得检索",
                        trigger_conditions=[],
                        recommended_strategies=[],
                        recommended_agents=[],
                        validation_count=2,
                        scope="knowledge_point",
                        version="v1",
                        evidence="仅验证",
                        confidence=0.95,
                        status="validated",
                    ),
                ]
            )
            await session.commit()

    async def _retrieve():
        async with factory() as session:
            return await service.retrieve_for_context(
                session,
                school_id=layer_env["school_id"],
                course_id=layer_env["course_id"],
                point_ids=[layer_env["p1"]],
                limit=10,
            )

    _run(_seed_rows())
    rows = _run(_retrieve())
    titles = {row["title"] for row in rows}
    assert "当前课程 active" in titles
    assert "过期的 active" not in titles
    assert "其他课程 active" not in titles
    assert "已验证但未生效" not in titles
    assert all(row["status"] == "active" for row in rows)


def test_supersede_and_expire_keep_versions_traceable(layer_env: dict) -> None:
    factory = layer_env["session_factory"]

    async def _seed():
        async with factory() as session:
            old = TeachingExperience(
                school_id=layer_env["school_id"],
                course_id=layer_env["course_id"],
                knowledge_point_id=layer_env["p1"],
                title="v1 经验",
                content="旧版本",
                trigger_conditions=[],
                recommended_strategies=[],
                recommended_agents=[],
                validation_count=2,
                scope="knowledge_point",
                version="v1",
                evidence="两次用例",
                confidence=0.8,
                status="active",
            )
            new = TeachingExperience(
                school_id=layer_env["school_id"],
                course_id=layer_env["course_id"],
                knowledge_point_id=layer_env["p1"],
                title="v2 经验",
                content="新版本",
                trigger_conditions=[],
                recommended_strategies=[],
                recommended_agents=[],
                validation_count=2,
                scope="knowledge_point",
                version="v2",
                evidence="两次新用例",
                confidence=0.9,
                status="active",
                expires_at=datetime.now(timezone.utc) - timedelta(days=1),
            )
            session.add_all([old, new])
            await session.commit()
            return old.id, new.id

    old_id, new_id = _run(_seed())

    async def _supersede():
        async with factory() as session:
            return await service.supersede_experience(
                session,
                old_experience_id=old_id,
                new_experience_id=new_id,
                reviewer_id=layer_env["teacher_id"],
            )

    old, new = _run(_supersede())
    assert new.supersedes_id == old.id
    assert old.status == "deprecated"
    assert old.deprecated_reason == f"superseded_by:{new.id}"

    async def _expire():
        async with factory() as session:
            return await service.expire_overdue(
                session, school_id=layer_env["school_id"]
            )

    expired = _run(_expire())
    assert expired == 1

    async def _check_new():
        async with factory() as session:
            return await session.get(TeachingExperience, new_id)

    assert _run(_check_new()).status == "deprecated"
    assert _run(_check_new()).deprecated_reason == "expired"


def test_experience_does_not_modify_agent_core_config(layer_env: dict) -> None:
    before_prompt = registry.get("alex").system_prompt
    before_tools = {item.name for item in registry.get("alex").tool_permissions}
    _run(
        _create(
            layer_env["session_factory"],
            **{
                **_base(layer_env),
                "agent_id": "alex",
                "recommended_agents": ["alex", "mia"],
                "content": "建议 Alex 先给图形，但不得修改其核心配置。",
            },
        )
    )
    assert registry.get("alex").system_prompt == before_prompt
    assert {
        item.name for item in registry.get("alex").tool_permissions
    } == before_tools
