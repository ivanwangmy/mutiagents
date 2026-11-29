from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.agents.registry import registry
from app.core.config import settings
from app.skills.evaluator import skill_evaluator
from app.skills.loader import skill_loader
from app.skills.planner import skill_planner
from app.skills.registry import (
    SkillInputError,
    SkillNotFoundError,
    skills_registry,
)
from app.tools.registry import tool_registry

router = APIRouter(tags=["tools"])


def _allowed_agents(name: str) -> list[str]:
    return [
        profile.id
        for profile in registry.all()
        if any(permission.name == name for permission in profile.tool_permissions)
    ]


def _usage_map() -> dict[str, list[str]]:
    """构建 Agent 授权映射；use_skill 是运行时虚拟工具，不参与注册表审计。"""
    usage: dict[str, list[str]] = {}
    for profile in registry.all():
        for permission in profile.tool_permissions:
            if permission.name == "use_skill":
                continue
            usage.setdefault(permission.name, []).append(profile.id)
    return usage


@router.get("/tools")
async def list_tools() -> list[dict]:
    """列出真实注册的工具元数据、安全等级与可使用的 Agent。"""
    items: list[dict] = []
    for tool in tool_registry.all():
        summary = tool.summary()
        summary["allowed_agents"] = _allowed_agents(tool.name)
        items.append(summary)
    items.append(
        {
            "name": "use_skill",
            "description": "加载 Agent 专属 Skill 能力模块并返回执行步骤",
            "category": "skill",
            "version": "1.0.0",
            "risk_level": "low",
            "security_level": "safe",
            "permission": "agent_profile",
            "requires_isolation": False,
            "parallel_safe": False,
            "max_retries": 0,
            "tags": ["skill", "methodology"],
            "timeout_seconds": 5.0,
            "error_policy": "缺少必填参数时返回 validation 错误与缺失字段，可补齐后重试",
            "allowed_agents": _allowed_agents("use_skill"),
        }
    )
    return items


@router.get("/tools/audit")
async def audit_tools() -> dict:
    """审计工具注册质量、分类覆盖与 Agent 授权引用是否一致。"""
    return tool_registry.audit(_usage_map())


@router.get("/skills")
async def list_skills(agent_id: str | None = None) -> dict:
    """列出 Skill 注册表真实状态；可按 Agent 过滤。"""
    if agent_id is not None:
        try:
            profile = registry.get(agent_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"Agent 不存在：{agent_id}") from exc
        skills = skills_registry.for_agent(profile.id)
        return {
            "agent_id": profile.id,
            "skills": [
                {
                    "name": skill.name,
                    "id": skill.id,
                    "version": skill.version,
                    "category": skill.category,
                    "description": skill.description,
                    "when_to_use": skill.when_to_use,
                    "required_inputs": skill.required_inputs,
                    "required_tools": skill.required_tools,
                    "output_fields": list(
                        (skill.output_schema.get("properties") or {}).keys()
                    ),
                    "quality_rules": skill.quality_rules,
                    "enabled": skills_registry.is_enabled(skill.name),
                    "limitations": skill.limitations,
                }
                for skill in skills
            ],
        }
    return {
        "stats": skills_registry.stats(),
        "agents": {
            profile.id: [skill.name for skill in skills_registry.for_agent(profile.id)]
            for profile in registry.all()
        },
    }


@router.get("/skills/match")
async def match_skills(
    agent_id: str = Query(..., description="Agent id"),
    query: str = Query(..., min_length=1, description="任务描述"),
    limit: int = Query(3, ge=1, le=6),
) -> dict:
    """按任务描述检索候选 Skill，用于验证技能发现与选择机制。"""
    try:
        profile = registry.get(agent_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Agent 不存在：{agent_id}") from exc
    matches = skills_registry.match(profile, query, limit=limit)
    return {
        "agent_id": profile.id,
        "query": query,
        "matches": [item.to_payload() for item in matches],
    }


@router.get("/skills/plan")
async def plan_skills(
    agent_id: str = Query(..., description="Agent id"),
    query: str = Query(..., min_length=1, description="任务描述"),
    limit: int = Query(3, ge=1, le=6),
) -> dict:
    """按任务规划 Skill 组合与顺序；不强制每个任务都调用 Skill。"""
    try:
        profile = registry.get(agent_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Agent 不存在：{agent_id}") from exc
    plan = skill_planner.plan(
        profile,
        query,
        limit=min(limit, settings.skill_plan_limit),
    )
    return plan.to_payload()


@router.get("/skills/audit")
async def audit_skills() -> dict:
    """检查重复能力、空壳 Skill 与越权引用。"""
    return skills_registry.audit()


@router.get("/skills/{skill_name}")
async def get_skill(skill_name: str, agent_id: str = Query(...)) -> dict:
    """按需加载单个 Skill 的完整方法论与输出契约。"""
    try:
        profile = registry.get(agent_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Agent 不存在：{agent_id}") from exc
    try:
        loaded = skill_loader.load(profile, skill_name)
    except SkillNotFoundError as exc:
        raise HTTPException(status_code=404, detail=f"Skill 不存在：{skill_name}") from exc
    except (PermissionError, RuntimeError) as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return loaded.to_payload()


class SkillEvaluationRequest(BaseModel):
    agent_id: str
    result: dict[str, Any]
    input: dict[str, Any] = Field(default_factory=dict)
    repair_attempts: int = Field(0, ge=0, le=settings.skill_repair_attempts)


@router.post("/skills/{skill_name}/evaluate")
async def evaluate_skill(skill_name: str, body: SkillEvaluationRequest) -> dict:
    """用真实规则机器校验 Skill 结构化结果（不代表事实正确）。"""
    try:
        profile = registry.get(body.agent_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Agent 不存在：{body.agent_id}") from exc
    try:
        loaded = skill_loader.load(profile, skill_name)
        skills_registry.validate_inputs(profile, skill_name, body.input)
    except SkillNotFoundError as exc:
        raise HTTPException(status_code=404, detail=f"Skill 不存在：{skill_name}") from exc
    except SkillInputError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (PermissionError, RuntimeError) as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    evaluation = skill_evaluator.evaluate(
        loaded.skill,
        body.result,
        repair_attempts=body.repair_attempts,
    )
    return {
        "skill": skill_name,
        "input": body.input,
        "evaluation": evaluation.to_payload(),
    }
