"""P6：三 Agent 能力差异化、参与者隔离与讨论协作的独立测试。"""

from __future__ import annotations

import asyncio
import json

import pytest
from pydantic import ValidationError

from app.agents import discussion
from app.agents.audit import audit_capability_profiles, audit_participants
from app.agents.config import PersonaSpec
from app.agents.discussion import DiscussionRunner
from app.agents.registry import registry
from app.core.budget import needs_wrap_up
from app.core.config import settings
from app.model.base import ModelResponse, ModelUsage


class _FakeBusMessage:
    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def to_dict(self) -> dict:
        return self.payload


class FakeBus:
    def __init__(self) -> None:
        self.published: list[dict] = []

    async def history(self, conversation_id: str, limit: int = 30) -> list[dict]:
        return []

    async def publish(self, **kwargs) -> _FakeBusMessage:
        record = {
            "id": f"msg-{len(self.published) + 1}",
            "conversation_id": kwargs["conversation_id"],
            "task_id": kwargs.get("task_id"),
            "sender_type": "agent" if kwargs.get("sender_agent_id") else "user",
            "sender_agent_id": kwargs.get("sender_agent_id"),
            "receiver_agent_id": kwargs.get("receiver_agent_id"),
            "message_type": kwargs.get("message_type", "message"),
            "content": kwargs.get("content", ""),
            "reply_to_message_id": kwargs.get("reply_to_message_id"),
            "timestamp": "2026-01-01T00:00:00+00:00",
            "metadata": kwargs.get("metadata") or {},
        }
        self.published.append(record)
        return _FakeBusMessage(record)


class FakeBroker:
    def __init__(self) -> None:
        self.events: list[dict] = []

    async def emit(self, event_type: str, **kwargs):
        self.events.append({"event_type": event_type, **kwargs})
        return None


class ScriptedProvider:
    is_fake = True
    supports_native_tools = False

    def __init__(self, replies: list[str]) -> None:
        self.replies = list(replies)
        self.calls = 0

    async def complete(self, messages, **kwargs) -> ModelResponse:
        assert self.replies, "脚本回复已用尽，说明调度轮次超出预期"
        self.calls += 1
        return ModelResponse(
            content=self.replies.pop(0),
            finish_reason="stop",
            usage=ModelUsage(prompt_tokens=10, completion_tokens=5),
            model="scripted",
        )


class FakeModelRegistry:
    def __init__(self, provider: ScriptedProvider) -> None:
        self.provider = provider

    def get(self, **kwargs):
        return self.provider


def _decision(action: str, receiver: str | None = None, content: str = "内容") -> str:
    return json.dumps(
        {
            "action": action,
            "receiver": receiver,
            "content": content,
            "reason": "测试",
            "tool": None,
            "reply_to": None,
        },
        ensure_ascii=False,
    )


def test_capability_profiles_are_independent_and_auditable() -> None:
    audit = audit_capability_profiles()
    assert audit["ok"] is True, audit["issues"]
    agents = audit["agents"]
    assert set(agents) == {"alex", "mia", "ethan"}

    # 每个 Agent 的偏好工具都真实可用
    for info in agents.values():
        assert info["strengths"]
        assert info["preferred_tools"]
        assert set(info["preferred_tools"]) <= set(info["available_tools"])

    # 工具偏好确实分化，而不是同一套工具换个说法
    assert "statistics" in agents["alex"]["preferred_tools"]
    assert "learning_analytics_query" in agents["mia"]["preferred_tools"]
    assert "learning_analytics_query" not in agents["alex"]["preferred_tools"]
    assert "data_visualization" in agents["mia"]["preferred_tools"]
    assert "source_comparison" in agents["ethan"]["preferred_tools"]
    assert any(audit["exclusive_preferred_tools"].values())


def test_capability_block_is_rendered_in_each_prompt() -> None:
    registry.load()
    roles = set()
    for profile in registry.all():
        assert "能力画像" in profile.system_prompt
        assert "工具偏好" in profile.system_prompt
        assert "能力边界" in profile.system_prompt
        roles.add(profile.capability.collaboration_role)
    assert len(roles) == 3


def test_preferred_tool_must_be_authorized() -> None:
    base = {
        "id": "alex",
        "name": "Alex",
        "role": "teacher",
        "role_label": "教师",
        "avatar": "/agents/alex.png",
        "theme_color": "#000000",
        "short_description": "x",
        "introduction": "y",
        "personality_tags": ["a"],
        "tool_permissions": [{"name": "calculator", "max_calls_per_task": 1}],
        "capability": {
            "strengths": ["理论分析"],
            "preferred_tools": ["statistics"],
            "boundaries": ["不编造"],
            "collaboration_role": "把关",
        },
    }
    with pytest.raises(ValidationError):
        PersonaSpec.model_validate(base)


def test_participants_scope_is_isolated() -> None:
    solo = audit_participants(["alex"])
    assert solo["ok"] is True, solo["issues"]
    assert solo["excluded"] == ["mia", "ethan"]
    assert "critical_questioning" not in solo["reachable_skills"]["alex"]
    assert "knowledge_organization" not in solo["reachable_skills"]["alex"]
    assert "statistics" in solo["reachable_tools"]["alex"]

    mia_only = audit_participants(["mia"])
    assert {
        "course_profile_query",
        "knowledge_graph_query",
        "learning_evidence_query",
    } <= set(mia_only["reachable_tools"]["mia"])
    assert "learning_evidence_query" not in solo["reachable_tools"]["alex"]

    full = audit_participants(["alex", "mia", "ethan"])
    assert full["ok"] is True, full["issues"]
    assert full["excluded"] == []


def test_runner_rejects_non_participant_from_checkpoint() -> None:
    registry.load()
    runner = DiscussionRunner(
        conversation_id="c", task_id="t", question="q", participants=["alex", "mia"]
    )
    command = asyncio.run(runner._agent_turn({"active_agent": "ethan", "turn": 0}))
    assert command.update["stop_reason"] == "participant_violation"


def test_turn_brief_reports_open_disputes_and_convergence() -> None:
    registry.load()
    runner = DiscussionRunner(
        conversation_id="c", task_id="t", question="q", participants=["alex", "mia", "ethan"]
    )
    state = {
        "turn": 3,
        "spoken_counts": {"alex": 2, "mia": 1},
        "open_disputes": [
            {
                "id": "msg-3",
                "challenger": "ethan",
                "target": "alex",
                "claim": "这个结论有反例",
            }
        ],
    }
    brief = runner._turn_brief(state, registry.get("alex"))
    assert "msg-3" in brief
    assert "尚未解决的分歧" in brief
    assert "收束提示" in brief
    assert "论证结构检查" in brief


def test_needs_wrap_up_reserves_final_answer_budget() -> None:
    assert needs_wrap_up(
        remaining_tokens=1000, prompt_tokens=500, reserve_tokens=800
    )
    assert not needs_wrap_up(
        remaining_tokens=5000, prompt_tokens=500, reserve_tokens=800
    )


def test_wrap_up_turn_generates_real_conclusion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registry.load()
    bus = FakeBus()
    broker = FakeBroker()
    provider = ScriptedProvider([_decision("FINISH", content="结论：分歧已说明。")])
    monkeypatch.setattr(discussion, "message_bus", bus)
    monkeypatch.setattr(discussion, "event_broker", broker)
    monkeypatch.setattr(discussion, "model_registry", FakeModelRegistry(provider))
    monkeypatch.setattr(settings, "task_token_budget", 800)
    monkeypatch.setattr(settings, "task_final_reserve_tokens", 500)
    monkeypatch.setattr(discussion, "estimate_messages_tokens", lambda _m: 100)

    runner = DiscussionRunner(
        conversation_id="c", task_id="t", question="q", participants=["alex", "mia"]
    )
    command = asyncio.run(
        runner._wrap_up_turn(
            profile=registry.get("alex"),
            agent_id="alex",
            state={
                "turn": 1,
                "prompt_tokens": 10,
                "completion_tokens": 5,
                "sent_count": 1,
                "messages": [],
            },
            spent_tokens=15,
        )
    )
    assert provider.calls == 1
    assert command.update["stop_reason"] == "budget_wrap_up"
    assert command.update["messages"][0]["message_type"] == "conclusion"
    assert "结论" in command.update["messages"][0]["content"]


def test_challenge_then_reply_marks_dispute_resolved(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registry.load()
    bus = FakeBus()
    broker = FakeBroker()
    provider = ScriptedProvider(
        [
            _decision("CHALLENGE", "mia", "这个结论在极端值下不成立"),
            json.dumps(
                {
                    "action": "RESPOND",
                    "receiver": None,
                    "content": "我回应：极端值属于边界条件，结论可加限定。",
                    "reason": "回应质疑",
                    "tool": None,
                    "reply_to": "m1",
                    "next_speaker": None,
                },
                ensure_ascii=False,
            ),
            _decision("FINISH", content=""),
            _decision("FINISH", content=""),
        ]
    )

    async def _no_record(self, *args, **kwargs) -> None:
        return None

    monkeypatch.setattr(discussion, "message_bus", bus)
    monkeypatch.setattr(discussion, "event_broker", broker)
    monkeypatch.setattr(discussion, "model_registry", FakeModelRegistry(provider))
    monkeypatch.setattr(DiscussionRunner, "_record_decision", _no_record)

    runner = DiscussionRunner(
        conversation_id="c", task_id="t", question="q", participants=["alex", "mia"]
    )
    result = asyncio.run(runner.run())
    assert result.resolved_disputes == 1
    assert result.open_disputes == 0
    assert bus.published[0]["message_type"] == "challenge"
