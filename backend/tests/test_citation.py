from __future__ import annotations

import asyncio

import pytest

from app.agents import discussion
from app.agents.discussion import DiscussionRunner
from app.agents.registry import registry
from app.services.citation import extract_citations, verify_citation


class _FakeMessage:
    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def to_dict(self) -> dict:
        return self.payload


class FakeBus:
    def __init__(self) -> None:
        self.published: list[dict] = []

    async def publish(self, **kwargs) -> _FakeMessage:
        self.published.append(kwargs)
        return _FakeMessage({"id": "msg-1", **kwargs})


class FakeBroker:
    def __init__(self) -> None:
        self.events: list[dict] = []

    async def emit(self, event_type: str, **kwargs):
        self.events.append({"event_type": event_type, **kwargs})
        return None


@pytest.fixture(autouse=True)
def _load_registry() -> None:
    registry.load()
    yield


# ---------- 纯函数单元 ----------

def test_extract_citations_parses_pages() -> None:
    assert extract_citations("见 [p2] 与 [p10]") == [2, 10]
    assert extract_citations("无引用") == []
    assert extract_citations("[P3] 和 [ p4 ]") == [3, 4]
    assert extract_citations("") == []


def test_verify_citation_accepts_valid_and_rejects_invalid() -> None:
    ok = verify_citation("依据 [p2] 的定义", {2, 3})
    assert ok.ok and ok.attempted == [2] and ok.invalid == []

    bad = verify_citation("参考 [p5] 和 [p2]", {2, 3})
    assert not bad.ok
    assert bad.invalid == [5]
    assert bad.reason == "page_not_in_snapshot"
    assert bad.available == [2, 3]


def test_verify_citation_no_available_allows_none() -> None:
    verdict = verify_citation("[p99]", None)
    assert not verdict.ok
    assert verdict.invalid == [99]


# ---------- 发布门控集成 ----------

def test_publish_rejects_bad_citation(monkeypatch: pytest.MonkeyPatch) -> None:
    bus = FakeBus()
    broker = FakeBroker()
    monkeypatch.setattr(discussion, "message_bus", bus)
    monkeypatch.setattr(discussion, "event_broker", broker)

    runner = DiscussionRunner(
        conversation_id="c1",
        task_id="t1",
        question="q",
        participants=["alex"],
        classroom_available_pages={2, 3},
    )
    result = asyncio.run(
        runner._publish(
            agent_id="alex",
            message_type="response",
            content="见 [p9]",
            receiver=None,
            decision={"action": "RESPOND"},
            reply_to=None,
        )
    )
    assert result is None
    assert bus.published == []  # 未发布
    events = [e for e in broker.events if e["event_type"] == "citation_rejected"]
    assert len(events) == 1
    payload = events[0]["payload"]
    assert payload["invalid_citations"] == [9]
    assert payload["available_pages"] == [2, 3]
    assert payload["reason"] == "page_not_in_snapshot"


def test_publish_accepts_valid_citation(monkeypatch: pytest.MonkeyPatch) -> None:
    bus = FakeBus()
    broker = FakeBroker()
    monkeypatch.setattr(discussion, "message_bus", bus)
    monkeypatch.setattr(discussion, "event_broker", broker)

    runner = DiscussionRunner(
        conversation_id="c1",
        task_id="t1",
        question="q",
        participants=["alex"],
        classroom_available_pages={2, 3},
    )
    result = asyncio.run(
        runner._publish(
            agent_id="alex",
            message_type="response",
            content="见 [p2]",
            receiver=None,
            decision={"action": "RESPOND"},
            reply_to=None,
        )
    )
    assert result is not None
    assert result["content"] == "见 [p2]"
    assert len(bus.published) == 1
    assert not any(e["event_type"] == "citation_rejected" for e in broker.events)


def test_publish_no_classroom_gate_lets_anything_through(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bus = FakeBus()
    broker = FakeBroker()
    monkeypatch.setattr(discussion, "message_bus", bus)
    monkeypatch.setattr(discussion, "event_broker", broker)

    runner = DiscussionRunner(
        conversation_id="c1",
        task_id="t1",
        question="q",
        participants=["alex"],
    )
    result = asyncio.run(
        runner._publish(
            agent_id="alex",
            message_type="response",
            content="随便 [p999]",
            receiver=None,
            decision={"action": "RESPOND"},
            reply_to=None,
        )
    )
    assert result is not None
    assert len(bus.published) == 1
