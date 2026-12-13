from __future__ import annotations

import asyncio
import json

import pytest

from app.agents import discussion
from app.agents.discussion import DiscussionRunner
from app.agents.registry import registry
from app.api.routes.conversations import HIDDEN_EVENT_TYPES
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
    def __init__(self, replies: list[str]) -> None:
        self.replies = list(replies)
        self.calls = 0
        self.requests: list[list[dict]] = []

    @property
    def supports_native_tools(self) -> bool:
        return False

    async def complete(self, messages, **kwargs) -> ModelResponse:
        assert self.replies, "脚本回复已用尽，说明调度轮次超出预期"
        self.calls += 1
        self.requests.append(list(messages))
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


def _load_registry() -> None:
    if not registry.is_loaded():
        registry.load()


def _decision(
    action: str,
    receiver: str | None = None,
    content: str = "内容",
    next_speaker: str | None = None,
) -> str:
    return json.dumps(
        {
            "action": action,
            "receiver": receiver,
            "content": content,
            "reason": "测试",
            "tool": None,
            "reply_to": None,
            "next_speaker": next_speaker,
        },
        ensure_ascii=False,
    )


def _plan(
    agents: list[str],
    *,
    problem_type: str = "concept_explanation",
    depth: str = "basic",
    strategies: list[str] | None = None,
    scheduler_fallback: bool = False,
    hint_only: bool = False,
) -> dict:
    return {
        "plan_id": "plan_test",
        "problem_type": problem_type,
        "teaching_goal": "understand",
        "depth": depth,
        "knowledge_points": [],
        "prerequisite_diagnosis": [],
        "strategies": strategies or ["conceptual_explanation"],
        "agents": [
            {
                "agent_id": agent_id,
                "role": "primary_explainer"
                if agent_id == "alex"
                else "knowledge_connector",
                "focus": ["定义", "成立条件"],
                "reason": "测试分工",
            }
            for agent_id in agents
        ],
        "tools": {},
        "quality_checks": [],
        "synthesis": {"required": False, "agent_id": None, "reason": ""},
        "preference_applied": {
            "style": "hint_first" if hint_only else "auto",
            "label": "先给提示" if hint_only else "自动选择",
            "strategies": ["socratic_guidance"] if hint_only else [],
            "conflict": False,
            "first_round": "hint_only" if hint_only else "full",
        },
        "fallback": False,
        "scheduler_fallback": scheduler_fallback,
        "warnings": [],
        "created_at": "2026-01-01T00:00:00+00:00",
    }


def _run(
    monkeypatch: pytest.MonkeyPatch,
    replies: list[str],
    participants: list[str],
    question: str,
    *,
    plan: dict | None = None,
    teaching_context: dict | None = None,
):
    _load_registry()
    fake_bus = FakeBus()
    fake_broker = FakeBroker()
    provider = ScriptedProvider(replies)

    async def _no_record(self, *args, **kwargs) -> None:
        return None

    monkeypatch.setattr(discussion, "message_bus", fake_bus)
    monkeypatch.setattr(discussion, "event_broker", fake_broker)
    monkeypatch.setattr(discussion, "model_registry", FakeModelRegistry(provider))
    monkeypatch.setattr(DiscussionRunner, "_record_decision", _no_record)

    runner = DiscussionRunner(
        conversation_id="conv-plan",
        task_id="task-plan",
        question=question,
        participants=participants,
        teaching_plan=plan,
        teaching_context=teaching_context,
    )
    result = asyncio.run(runner.run())
    return result, fake_bus, fake_broker, provider, runner


def test_single_planned_agent_keeps_lead_and_bounds_review(monkeypatch: pytest.MonkeyPatch) -> None:
    result, bus, broker, provider, runner = _run(
        monkeypatch,
        [_decision("RESPOND", content="导数是瞬时变化率。"), _decision("WAIT")],
        ["alex", "mia", "ethan"],
        "解释导数的定义",
        plan=_plan(["alex"]),
    )
    assert [item["sender_agent_id"] for item in bus.published] == ["alex"]
    assert provider.calls == 2
    skipped = {
        event["agent_id"]
        for event in broker.events
        if event["event_type"] == "agent_skipped"
    }
    assert runner._plan_sequence == ["alex", "mia"]
    assert skipped == {"ethan"}
    assert result.stop_reason == "finish"


def test_two_planned_agents_skip_third(monkeypatch: pytest.MonkeyPatch) -> None:
    result, bus, broker, provider, _ = _run(
        monkeypatch,
        [
            _decision("RESPOND", content="先讲定义。"),
            _decision("RESPOND", content="补一条先修关系。"),
        ],
        ["alex", "mia", "ethan"],
        "解释需求与需求量的区别",
        plan=_plan(["alex", "mia"]),
    )
    assert [item["sender_agent_id"] for item in bus.published] == ["alex", "mia"]
    assert provider.calls == 2
    skipped = {
        event["agent_id"]
        for event in broker.events
        if event["event_type"] == "agent_skipped"
    }
    assert skipped == {"ethan"}
    assert result.stop_reason == "finish"


def test_plan_drops_non_participant(monkeypatch: pytest.MonkeyPatch) -> None:
    result, bus, _, provider, runner = _run(
        monkeypatch,
        [_decision("RESPOND", content="只讲定义。"), _decision("WAIT")],
        ["alex", "mia"],
        "解释导数的定义",
        plan=_plan(["alex", "ethan"]),
    )
    assert runner._plan_sequence == ["alex", "mia"]
    assert runner.plan_warnings == ["plan_invalid_agent:ethan"]
    assert [item["sender_agent_id"] for item in bus.published] == ["alex"]
    assert provider.calls == 2


def test_next_speaker_outside_plan_is_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    result, bus, _, _, _ = _run(
        monkeypatch,
        [
            _decision("RESPOND", content="先讲定义。", next_speaker="ethan"),
            _decision("RESPOND", content="我补充课程关联。"),
        ],
        ["alex", "mia", "ethan"],
        "解释需求与需求量的区别",
        plan=_plan(["alex", "mia"]),
    )
    assert [item["sender_agent_id"] for item in bus.published] == ["alex", "mia"]


def test_planner_fallback_uses_legacy_opener_with_bounded_review(monkeypatch: pytest.MonkeyPatch) -> None:
    result, bus, broker, provider, runner = _run(
        monkeypatch,
        [
            _decision("RESPOND", content="我先梳理学习路径。"),
            _decision("WAIT"),
        ],
        ["alex", "mia", "ethan"],
        "我不懂，能不能讲讲学习步骤",
        plan=_plan(["alex"], scheduler_fallback=True),
    )
    assert runner._plan_sequence == ["mia", "alex"]
    assert runner.teaching_plan["synthesis"]["agent_id"] == "mia"
    assert bus.published[0]["sender_agent_id"] == "mia"
    assert [a["agent"] for a in result.actions] == ["mia", "alex"]
    assert provider.calls == 2
    assert {e["agent_id"] for e in broker.events if e["event_type"] == "agent_skipped"} == {"ethan"}


def test_plan_prompt_injects_plan_and_agent_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    teaching_context = {
        "user_id": "u1",
        "user_role": "student",
        "scene": "discussion",
        "conversation_id": "conv-plan",
        "course": {"name": "微观经济学", "term": "2026-1", "class_name": "1班"},
        "knowledge_points": [
            {
                "id": "kp-1",
                "name": "需求价格弹性",
                "definition": "需求量变动百分比与价格变动百分比之比",
                "source_page": 12,
            }
        ],
        "evidence_summary": {"points": [], "overall_verdict": "no_evidence"},
        "preference": {"style": "hint_first", "label": "先给提示"},
        "warnings": [],
    }
    _, _, _, provider, _ = _run(
        monkeypatch,
        [_decision("RESPOND", content="提示：先想价格变化会带来什么。"), _decision("WAIT")],
        ["alex", "mia"],
        "解释需求价格弹性",
        plan=_plan(["alex"], hint_only=True),
        teaching_context=teaching_context,
    )
    user_prompt = provider.requests[0][-1]["content"]
    assert "## 教学计划" in user_prompt
    assert "只给提示" in user_prompt
    assert "【Alex 专用" in user_prompt
    assert "需求价格弹性" in user_prompt
    assert provider.calls == 2
    reviewer_prompt = provider.requests[1][-1]["content"]
    assert "只给提示" in reviewer_prompt
    assert "需求价格弹性" in reviewer_prompt
    assert "【Alex 专用" not in reviewer_prompt


def test_plan_wait_stops_without_messages(monkeypatch: pytest.MonkeyPatch) -> None:
    result, bus, _, provider, _ = _run(
        monkeypatch,
        [_decision("WAIT", content=""), _decision("WAIT", content="")],
        ["alex", "mia"],
        "解释需求与需求量的区别",
        plan=_plan(["alex", "mia"]),
    )
    assert bus.published == []
    assert provider.calls == 2
    assert result.stop_reason == "no_participant_willing"


def test_rule_fallback_still_follows_plan(monkeypatch: pytest.MonkeyPatch) -> None:
    # 仅「分类规则未命中」不应让调度退回旧轮转。
    plan = _plan(["alex"])
    plan["fallback"] = True
    result, bus, broker, provider, runner = _run(
        monkeypatch,
        [_decision("RESPOND", content="先讲定义。"), _decision("WAIT")],
        ["alex", "mia", "ethan"],
        "随便聊聊这个概念",
        plan=plan,
    )
    assert runner._plan_sequence == ["alex", "mia"]
    assert [item["sender_agent_id"] for item in bus.published] == ["alex"]
    assert provider.calls == 2
    assert {e["agent_id"] for e in broker.events if e["event_type"] == "agent_skipped"} == {"ethan"}


def test_internal_plan_events_are_hidden() -> None:
    assert {"teaching_plan_ready", "agent_skipped"} <= HIDDEN_EVENT_TYPES
