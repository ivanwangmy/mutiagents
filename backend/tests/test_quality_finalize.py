from __future__ import annotations

import asyncio
import json

import pytest

from app.agents import discussion
from app.agents.discussion import DiscussionRunner
from app.agents.registry import registry
from app.model.base import ModelError, ModelResponse, ModelUsage
from app.services.quality_checker import run_quality_checks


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
    supports_native_tools = False

    def __init__(self, replies: list[str], *, fail_when_exhausted: bool = False) -> None:
        self.replies = list(replies)
        self.fail_when_exhausted = fail_when_exhausted
        self.calls = 0

    async def complete(self, messages, **kwargs) -> ModelResponse:
        self.calls += 1
        if not self.replies:
            if self.fail_when_exhausted:
                raise ModelError("整合调用失败", kind="api_error")
            raise AssertionError("脚本回复已用尽")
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


def _decision(action: str, content: str = "内容") -> str:
    return json.dumps(
        {
            "action": action,
            "receiver": None,
            "content": content,
            "reason": "测试",
            "tool": None,
            "reply_to": None,
            "next_speaker": None,
        },
        ensure_ascii=False,
    )


def _msg(
    message_id: str,
    content: str,
    *,
    sender: str = "alex",
    message_type: str = "response",
) -> dict:
    return {
        "id": message_id,
        "sender_type": "agent",
        "sender_agent_id": sender,
        "message_type": message_type,
        "content": content,
    }


def _plan(
    agents: list[str],
    *,
    checks: list[str] | None = None,
    synthesis: dict | None = None,
    strategies: list[str] | None = None,
    diagnosis: list[dict] | None = None,
) -> dict:
    return {
        "plan_id": "plan-finalize",
        "problem_type": "concept_explanation",
        "teaching_goal": "understand",
        "depth": "basic",
        "knowledge_points": [],
        "prerequisite_diagnosis": diagnosis or [],
        "strategies": strategies or ["conceptual_explanation"],
        "agents": [
            {
                "agent_id": agent_id,
                "role": "primary_explainer"
                if agent_id == "alex"
                else "knowledge_connector",
                "focus": ["定义"],
                "reason": "测试分工",
            }
            for agent_id in agents
        ],
        "tools": {},
        "quality_checks": checks or [],
        "synthesis": synthesis
        or {"required": False, "agent_id": None, "reason": ""},
        "preference_applied": {
            "style": "auto",
            "label": "自动选择",
            "strategies": [],
            "conflict": False,
            "first_round": "full",
        },
        "fallback": False,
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
    fail_when_exhausted: bool = False,
):
    _load_registry()
    bus = FakeBus()
    broker = FakeBroker()
    provider = ScriptedProvider(replies, fail_when_exhausted=fail_when_exhausted)

    async def _noop(self, *args, **kwargs) -> None:
        return None

    monkeypatch.setattr(discussion, "message_bus", bus)
    monkeypatch.setattr(discussion, "event_broker", broker)
    monkeypatch.setattr(discussion, "model_registry", FakeModelRegistry(provider))
    monkeypatch.setattr(DiscussionRunner, "_record_decision", _noop)
    monkeypatch.setattr(DiscussionRunner, "_persist_quality_report", _noop)

    runner = DiscussionRunner(
        conversation_id="conv-finalize",
        task_id="task-finalize",
        question=question,
        participants=participants,
        teaching_plan=plan,
    )
    result = asyncio.run(runner.run())
    return result, bus, broker, provider


# ---------- 规则检查 ----------


def test_knowledge_citation_requires_marker() -> None:
    report = run_quality_checks(
        checks=["knowledge_citation"],
        plan=_plan(["alex"]),
        messages=[
            _msg(
                "m1",
                "导数是函数在某一点的瞬时变化率，可以用极限严格定义并解释其含义。",
            )
        ],
    )
    assert report["checks"][0]["status"] == "failed"
    assert report["issues"][0]["code"] == "knowledge_citation_missing"


def test_knowledge_citation_passes_with_source() -> None:
    report = run_quality_checks(
        checks=["knowledge_citation"],
        plan=_plan(["alex"]),
        messages=[
            _msg(
                "m1",
                "导数是瞬时变化率（来源：教材第 2 页），这是课程知识库中的定义。",
            )
        ],
    )
    assert report["checks"][0]["status"] == "passed"


def test_duplicate_responses_are_flagged() -> None:
    text = "导数的几何意义是曲线在该点切线的斜率，这一点需要结合图形理解。" * 2
    report = run_quality_checks(
        checks=["no_duplicate"],
        plan=_plan(["alex", "mia"]),
        messages=[_msg("m1", text), _msg("m2", text, sender="mia")],
    )
    assert report["checks"][0]["status"] == "failed"
    assert report["issues"][0]["code"] == "redundant_response"


def test_prerequisite_mentioned_uses_plan_diagnosis() -> None:
    diagnosis = [
        {
            "point_id": "kp-p",
            "point_name": "需求价格弹性",
            "diagnosis": "struggling",
            "confidence": 0.8,
            "evidence_count": 2,
            "reason": "重复错误",
        }
    ]
    plan = _plan(["alex"], diagnosis=diagnosis)
    failed = run_quality_checks(
        checks=["prerequisite_mentioned"],
        plan=plan,
        messages=[_msg("m1", "我们从需求函数开始讲起。")],
    )
    assert failed["checks"][0]["status"] == "failed"

    passed = run_quality_checks(
        checks=["prerequisite_mentioned"],
        plan=plan,
        messages=[_msg("m1", "先补一下需求价格弹性的定义，再讲目标内容。")],
    )
    assert passed["checks"][0]["status"] == "passed"


def test_prerequisite_check_skipped_without_gap() -> None:
    diagnosis = [
        {
            "point_id": "kp-p",
            "point_name": "需求价格弹性",
            "diagnosis": "unknown",
            "confidence": 0.0,
            "evidence_count": 0,
            "reason": "无数据",
        }
    ]
    report = run_quality_checks(
        checks=["prerequisite_mentioned"],
        plan=_plan(["alex"], diagnosis=diagnosis),
        messages=[_msg("m1", "我们从需求函数开始讲起。")],
    )
    assert report["checks"][0]["status"] == "skipped"


def test_artifact_required_detects_missing_code_or_chart() -> None:
    plan = _plan(["mia"], strategies=["code_experiment"])
    failed = run_quality_checks(
        checks=["artifact_required"],
        plan=plan,
        messages=[_msg("m1", "先读取数据，再做描述统计。", sender="mia")],
    )
    assert failed["checks"][0]["status"] == "failed"

    passed = run_quality_checks(
        checks=["artifact_required"],
        plan=plan,
        messages=[_msg("m1", "```python\nimport pandas as pd\n```", sender="mia")],
    )
    assert passed["checks"][0]["status"] == "passed"


def test_invalid_page_citation_is_flagged() -> None:
    report = run_quality_checks(
        checks=["no_hallucination"],
        plan=_plan(["alex"]),
        messages=[_msg("m1", "这个结论见 [p9]，可以对照课件。")],
        available_pages={2, 3},
    )
    assert report["checks"][0]["status"] == "failed"
    assert report["issues"][0]["code"] == "artifact_invalid"


def test_depth_match_is_skipped_not_faked() -> None:
    report = run_quality_checks(
        checks=["depth_match"],
        plan=_plan(["alex"]),
        messages=[_msg("m1", "内容")],
    )
    assert report["checks"][0]["status"] == "skipped"


# ---------- finalize ----------


def test_finalize_runs_checks_and_synthesis(monkeypatch: pytest.MonkeyPatch) -> None:
    plan = _plan(
        ["alex", "mia"],
        checks=["no_duplicate", "knowledge_citation"],
        synthesis={"required": True, "agent_id": "alex", "reason": "理论收束"},
    )
    result, bus, broker, provider = _run(
        monkeypatch,
        [
            _decision("RESPOND", "导数是局部变化率（来源：教材第 2 页）。"),
            _decision("RESPOND", "补充先修：极限与连续（来源：知识库）。"),
            json.dumps(
                {
                    "content": (
                        "结论：导数是瞬时变化率。\n依据：Alex 给出定义，Mia 补充先修。\n"
                        "仍存分歧：暂无实质分歧。\n下一步：用图形练习切线斜率。"
                    )
                },
                ensure_ascii=False,
            ),
        ],
        ["alex", "mia"],
        "跨课程分析导数及其先修知识",
        plan=plan,
    )
    assert provider.calls == 3
    assert [item["sender_agent_id"] for item in bus.published] == ["alex", "mia", "alex"]
    assert bus.published[-1]["message_type"] == "conclusion"
    assert bus.published[-1]["metadata"]["synthesis"] is True
    assert [item["id"] for item in bus.published][:2] == ["msg-1", "msg-2"]

    event_types = {event["event_type"] for event in broker.events}
    assert {"quality_check_completed", "synthesis_completed"} <= event_types
    statuses = {
        item["check"]: item["status"] for item in result.quality_report["checks"]
    }
    assert statuses["no_duplicate"] == "passed"
    assert statuses["knowledge_citation"] == "passed"


def test_finalize_skips_synthesis_for_single_agent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan = _plan(["alex"], checks=["no_duplicate"])
    result, bus, broker, provider = _run(
        monkeypatch,
        [_decision("RESPOND", "导数是瞬时变化率（来源：教材第 2 页）。")],
        ["alex"],
        "解释导数的定义",
        plan=plan,
    )
    assert provider.calls == 1
    assert [item["message_type"] for item in bus.published] == ["response"]
    assert result.quality_report["checks"][0]["status"] == "skipped"
    assert "quality_check_completed" in {
        event["event_type"] for event in broker.events
    }
    assert "synthesis_completed" not in {
        event["event_type"] for event in broker.events
    }


def test_synthesis_failure_does_not_publish_conclusion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan = _plan(
        ["alex", "mia"],
        synthesis={"required": True, "agent_id": "alex", "reason": "理论收束"},
    )
    result, bus, broker, _ = _run(
        monkeypatch,
        [
            _decision("RESPOND", "导数是局部变化率（来源：教材第 2 页）。"),
            _decision("RESPOND", "补充先修：极限与连续（来源：知识库）。"),
        ],
        ["alex", "mia"],
        "跨课程分析导数及其先修知识",
        plan=plan,
        fail_when_exhausted=True,
    )
    assert [item["message_type"] for item in bus.published] == ["response", "response"]
    event_types = {event["event_type"] for event in broker.events}
    assert "synthesis_failed" in event_types
    assert "synthesis_completed" not in event_types
    assert result.stop_reason == "finish"
