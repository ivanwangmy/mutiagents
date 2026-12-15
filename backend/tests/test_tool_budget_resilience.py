"""P1 回归：同一任务内重复工具调用去重 + 预算耗尽收尾，避免无回答。"""

from __future__ import annotations

import json

from app.agents.graph import (
    _call_signature,
    _compact_tool_digest,
    _seen_call_signatures,
)


def test_call_signature_is_argument_order_insensitive():
    a = _call_signature("learning_analytics_query", {"mode": "student", "days": 30})
    b = _call_signature("learning_analytics_query", {"days": 30, "mode": "student"})
    assert a == b
    c = _call_signature("learning_evidence_query", {"days": 30, "mode": "student"})
    assert a != c  # 不同工具名不混淆


def test_seen_signatures_from_assistant_messages():
    msgs = [
        {"role": "system", "content": "sys"},
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": "call-1", "function": {"name": "learning_analytics_query",
                          "arguments": json.dumps({"days": 30, "mode": "student"})}}
        ]},
        {"role": "tool", "tool_call_id": "call-1", "content": "{}"},
    ]
    seen = _seen_call_signatures(msgs)
    assert _call_signature("learning_analytics_query", {"mode": "student", "days": 30}) in seen
    assert _call_signature("learning_analytics_query", {"mode": "class", "days": 30}) not in seen


def test_seen_signatures_excludes_current_round_unexecuted_calls():
    """generate 阶段刚追加、还没执行的本轮 tool_calls 不能算作已调用，否则首轮全被误判重复。"""
    msgs = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "问"},
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": "call-fresh", "function": {"name": "learning_analytics_query",
                          "arguments": json.dumps({"days": 30, "mode": "student"})}}
        ]},
    ]
    assert _seen_call_signatures(msgs) == set()

    # 执行后回填了 tool 结果，下一轮相同签名才应被识别为重复
    msgs.append({"role": "tool", "tool_call_id": "call-fresh", "content": "{}"})
    assert _call_signature("learning_analytics_query", {"mode": "student", "days": 30}) in _seen_call_signatures(msgs)


def test_compact_tool_digest_skips_duplicates():
    msgs = [
        {"role": "tool", "content": '{"status":"duplicate","message":"重复"}'},
        {"role": "tool", "content": '{"ok":true,"total_events":6,"data_insufficient":false}'},
    ]
    digest = _compact_tool_digest(msgs)
    assert "duplicate" not in digest
    assert "total_events" in digest


def test_compact_tool_digest_empty_without_tool_results():
    assert _compact_tool_digest([{"role": "user", "content": "hi"}]) == ""
