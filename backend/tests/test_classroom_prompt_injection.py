import pytest

from app.agents.discussion import DiscussionRunner
from app.agents.executor import build_chat_messages
from app.agents.registry import registry


@pytest.fixture(autouse=True)
def _load_registry() -> None:
    registry.load()
    yield


def test_build_chat_messages_injects_context_block() -> None:
    profile = registry.get("alex")
    msgs = build_chat_messages(
        profile, "什么是弹性", [], context_block="【课堂课件上下文】[p2]"
    )
    assert msgs[0]["role"] == "system"
    assert "【课堂课件上下文】[p2]" in msgs[0]["content"]


def test_build_chat_messages_no_context_unchanged() -> None:
    profile = registry.get("alex")
    msgs = build_chat_messages(profile, "什么是弹性", [])
    assert "【课堂课件上下文】" not in msgs[0]["content"]
    assert msgs[-1] == {"role": "user", "content": "什么是弹性"}


def test_discussion_runner_injects_context_block() -> None:
    runner = DiscussionRunner(
        conversation_id="c1",
        task_id="t1",
        question="弹性",
        participants=["alex", "mia"],
        classroom_context_block="【课堂课件上下文】[p3]",
        classroom_available_pages={2, 3},
    )
    profile = registry.get("alex")
    msgs, _ = runner._request_messages(profile, {})
    user_msg = next(m for m in msgs if m["role"] == "user")
    assert "【课堂课件上下文】[p3]" in user_msg["content"]
    assert runner.classroom_available_pages == {2, 3}


def test_discussion_runner_no_context_no_gate() -> None:
    runner = DiscussionRunner(
        conversation_id="c1",
        task_id="t1",
        question="x",
        participants=["alex"],
    )
    profile = registry.get("alex")
    msgs, _ = runner._request_messages(profile, {})
    user_msg = next(m for m in msgs if m["role"] == "user")
    assert "【课堂课件上下文】" not in user_msg["content"]
    assert runner.classroom_available_pages is None
