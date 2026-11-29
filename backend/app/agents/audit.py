"""P6 能力差异化与参与者隔离审计（只读，不修改配置）。

目标：
1. 三个 Agent 的能力画像互不相同，工具偏好必须真实可用；
2. 只有用户选中的 Agent 才能参与任务，Skill/Tool 的存在不能绕过参与者限制；
3. 审计只报告问题，不做任何自动修复。
"""

from __future__ import annotations

from typing import Any

from app.agents.registry import registry
from app.skills.registry import skills_registry
from app.tools.permissions import tool_permission_manager


def _agent_skills(agent_id: str) -> set[str]:
    return {skill.name for skill in skills_registry.for_agent(agent_id)}


def audit_capability_profiles() -> dict[str, Any]:
    """检查能力画像完整性、工具偏好可用性与三 Agent 差异化程度。"""
    registry.load()
    skills_registry.load()
    issues: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    profiles: dict[str, Any] = {}

    for profile in registry.all():
        capability = profile.capability
        tools = tool_permission_manager.tools_for(profile)
        missing_preferred = [
            name for name in capability.preferred_tools if name not in tools
        ]
        if missing_preferred:
            issues.append(
                {
                    "type": "preferred_tool_unavailable",
                    "agent": profile.id,
                    "tools": missing_preferred,
                }
            )
        if not capability.strengths:
            issues.append({"type": "missing_strengths", "agent": profile.id})
        if not capability.boundaries:
            issues.append({"type": "missing_boundaries", "agent": profile.id})
        if not capability.collaboration_role:
            issues.append({"type": "missing_collaboration_role", "agent": profile.id})
        profiles[profile.id] = {
            "strengths": list(capability.strengths),
            "preferred_tools": list(capability.preferred_tools),
            "available_tools": sorted(tools),
            "skill_count": len(_agent_skills(profile.id)),
            "collaboration_role": capability.collaboration_role,
        }

    ids = [profile.id for profile in registry.all()]
    for index, left in enumerate(ids):
        for right in ids[index + 1 :]:
            if set(profiles[left]["strengths"]) == set(profiles[right]["strengths"]):
                issues.append({"type": "identical_strengths", "agents": [left, right]})

    # 至少有一项工具偏好只被某个 Agent 声明，证明差异化不是纯文案
    exclusive = {
        agent_id: sorted(
            set(info["preferred_tools"])
            - {
                tool
                for other, other_info in profiles.items()
                if other != agent_id
                for tool in other_info["preferred_tools"]
            }
        )
        for agent_id, info in profiles.items()
    }
    if not any(exclusive.values()):
        warnings.append({"type": "no_exclusive_preferred_tool"})

    return {
        "ok": not issues,
        "agents": profiles,
        "exclusive_preferred_tools": exclusive,
        "issues": issues,
        "warnings": warnings,
    }


def audit_participants(participants: list[str]) -> dict[str, Any]:
    """验证参与者隔离：非参与者专属能力不可被参与者触达。"""
    registry.load()
    skills_registry.load()
    selected = registry.validate_participants(participants)
    issues: list[dict[str, Any]] = []
    reachable_skills: dict[str, list[str]] = {}
    reachable_tools: dict[str, list[str]] = {}

    for agent_id in selected:
        profile = registry.get(agent_id)
        skills = sorted(_agent_skills(agent_id))
        tools = sorted(tool_permission_manager.tools_for(profile))
        reachable_skills[agent_id] = skills
        reachable_tools[agent_id] = tools
        for name in skills:
            skill, _handler = skills_registry.get(name)
            if agent_id not in skill.applicable_agents:
                issues.append(
                    {"type": "skill_scope_leak", "agent": agent_id, "skill": name}
                )
        allowed = {item.name for item in profile.tool_permissions}
        undeclared = [name for name in tools if name not in allowed]
        if undeclared:
            issues.append(
                {"type": "tool_scope_leak", "agent": agent_id, "tools": undeclared}
            )

    others = [agent_id for agent_id in ("alex", "mia", "ethan") if agent_id not in selected]
    reachable_all = {name for skills in reachable_skills.values() for name in skills}
    leaked: set[str] = set()
    for other in others:
        exclusive = _agent_skills(other) - {
            name for agent_id in selected for name in _agent_skills(agent_id)
        }
        leaked |= exclusive & reachable_all
    if leaked:
        issues.append(
            {
                "type": "non_participant_skill_reachable",
                "skills": sorted(leaked),
            }
        )

    return {
        "ok": not issues,
        "participants": selected,
        "excluded": others,
        "reachable_skills": reachable_skills,
        "reachable_tools": reachable_tools,
        "issues": issues,
    }


__all__ = ["audit_capability_profiles", "audit_participants"]
