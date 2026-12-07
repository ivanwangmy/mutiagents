"""第六轮 S3：独立模型评价。"""

from __future__ import annotations

import copy
import json

import pytest

from app.model.base import ModelError, ModelResponse, ModelUsage
from evaluation.judge import (
    JUDGE_SYSTEM_PROMPT,
    JudgeParseError,
    build_judge_messages,
    evaluate_with_judge,
    parse_judge_response,
    render_case_prompt,
    weighted_score,
)
from evaluation.loader import load_all_cases

CASE = copy.deepcopy(
    next(case for case in load_all_cases() if case["case_id"] == "KT-001")
)
ANSWER = "导数的几何意义是切线斜率，同时表示瞬时变化率，来自割线极限。" * 3

ALL_FIVE = {name: 5 for name in (
    "knowledge_accuracy",
    "teaching_value",
    "teaching_fit",
    "logic_integrity",
    "role_distinction",
    "prerequisite_recognition",
    "clarity",
)}


def _payload(scores: dict | None = None, **overrides) -> str:
    body = {
        "scores": scores or ALL_FIVE,
        "reasons": {name: "理由" for name in ALL_FIVE},
        "issues": [],
        "summary": "整体可用",
    }
    body.update(overrides)
    return json.dumps(body, ensure_ascii=False)


def test_judge_prompt_verifies_delivered_artifacts_not_mentions() -> None:
    assert "只说“我会出题”“这里有三道题”，或只提到题目主题，不算完成" in JUDGE_SYSTEM_PROMPT
    assert "工具调用成功不等于用户要求的内容已交付" in JUDGE_SYSTEM_PROMPT
    assert "明确指出哪些产物已交付、哪些缺失" in JUDGE_SYSTEM_PROMPT


class FakeJudge:
    name = "fake-judge"
    supports_native_tools = False

    def __init__(self, replies: list) -> None:
        self.replies = replies
        self.calls = 0
        self.seen: list[list[dict]] = []

    async def complete(self, messages, **kwargs) -> ModelResponse:
        self.seen.append(messages)
        reply = self.replies[min(self.calls, len(self.replies) - 1)]
        self.calls += 1
        if isinstance(reply, Exception):
            raise reply
        return ModelResponse(
            content=reply,
            finish_reason="stop",
            usage=ModelUsage(prompt_tokens=100, completion_tokens=50),
            model="fake-judge",
        )


@pytest.mark.asyncio
async def test_scored_success_and_weighted_score() -> None:
    scores = dict(ALL_FIVE)
    scores.update(
        {
            "knowledge_accuracy": 5,
            "teaching_value": 4,
            "teaching_fit": 4,
            "clarity": 3,
        }
    )
    provider = FakeJudge([_payload(scores)])
    result = await evaluate_with_judge(CASE, actual_output=ANSWER, provider=provider)
    assert result["status"] == "scored"
    # KT-001 rubric: 40 / 20 / 20 / 20，其余维度不参与加权。
    assert result["weighted_score"] == 84.0
    assert result["weighted_max"] == 100
    assert result["usage"] == {"prompt_tokens": 100, "completion_tokens": 50}
    assert result["attempts"] == 1


@pytest.mark.asyncio
async def test_parse_failure_retries_once() -> None:
    provider = FakeJudge(["不是 JSON", _payload()])
    result = await evaluate_with_judge(CASE, actual_output=ANSWER, provider=provider)
    assert result["status"] == "scored"
    assert result["attempts"] == 2
    assert result["usage"] == {"prompt_tokens": 200, "completion_tokens": 100}
    # 第二次请求带修复提示。
    assert len(provider.seen[1]) == 3


@pytest.mark.asyncio
async def test_parse_failure_twice_marks_judge_failed() -> None:
    provider = FakeJudge(["坏输出", "还是坏输出"])
    result = await evaluate_with_judge(CASE, actual_output=ANSWER, provider=provider)
    assert result["status"] == "judge_failed"
    assert "weighted_score" not in result
    assert "scores" not in result
    assert result["attempts"] == 2
    assert result["error"]


@pytest.mark.asyncio
async def test_missing_dimension_marks_judge_failed() -> None:
    scores = dict(ALL_FIVE)
    scores.pop("clarity")
    provider = FakeJudge([_payload(scores)])
    result = await evaluate_with_judge(CASE, actual_output=ANSWER, provider=provider)
    assert result["status"] == "judge_failed"
    assert "clarity" in result["error"]


@pytest.mark.asyncio
async def test_out_of_range_score_is_rejected() -> None:
    scores = dict(ALL_FIVE)
    scores["clarity"] = 7
    provider = FakeJudge([_payload(scores)])
    result = await evaluate_with_judge(CASE, actual_output=ANSWER, provider=provider)
    assert result["status"] == "judge_failed"


@pytest.mark.asyncio
async def test_empty_output_is_skipped_without_calling_model() -> None:
    provider = FakeJudge([_payload()])
    result = await evaluate_with_judge(CASE, actual_output="   ", provider=provider)
    assert result["status"] == "skipped"
    assert result["reason"] == "empty_output"
    assert provider.calls == 0


@pytest.mark.asyncio
async def test_missing_api_key_is_blocked() -> None:
    result = await evaluate_with_judge(
        CASE, actual_output=ANSWER, provider=None, api_key=""
    )
    assert result["status"] == "blocked"
    assert result["reason"] == "missing_api_key"
    assert "weighted_score" not in result


@pytest.mark.asyncio
async def test_model_error_marks_judge_failed() -> None:
    provider = FakeJudge([ModelError("网络超时", kind="network")])
    result = await evaluate_with_judge(CASE, actual_output=ANSWER, provider=provider)
    assert result["status"] == "judge_failed"
    assert "模型调用失败" in result["error"]


@pytest.mark.asyncio
async def test_judge_is_isolated_from_agent_prompt() -> None:
    provider = FakeJudge([_payload()])
    result = await evaluate_with_judge(CASE, actual_output=ANSWER, provider=provider)
    assert result["isolation"]["agent_prompt_used"] is False
    assert result["isolation"]["session_context_used"] is False
    messages = provider.seen[0]
    assert messages[0]["content"] == JUDGE_SYSTEM_PROMPT
    assert "你是 Alex" not in messages[0]["content"]
    assert "Alex" not in messages[0]["content"]
    assert CASE["user_input"] in messages[1]["content"]
    assert "导数的几何意义" in messages[1]["content"]


@pytest.mark.asyncio
async def test_long_output_is_truncated_in_prompt() -> None:
    provider = FakeJudge([_payload()])
    long_answer = "导数" * 4000
    await evaluate_with_judge(CASE, actual_output=long_answer, provider=provider)
    prompt = provider.seen[0][1]["content"]
    assert "已截断" in prompt
    assert len(prompt) < len(long_answer)


@pytest.mark.asyncio
async def test_weighted_score_ignores_dimensions_outside_rubric() -> None:
    scores = {name: 5 for name in ALL_FIVE}
    for name in scores:
        scores[name] = 0
    scores["knowledge_accuracy"] = 5
    score = weighted_score(CASE["scoring_rubric"], scores)
    assert score == 40.0


def test_parse_accepts_fenced_json() -> None:
    parsed = parse_judge_response("```json\n" + _payload() + "\n```")
    assert set(parsed["scores"]) == set(ALL_FIVE)


def test_parse_rejects_non_integer_score() -> None:
    scores = dict(ALL_FIVE)
    scores["clarity"] = 3.5
    with pytest.raises(JudgeParseError):
        parse_judge_response(_payload(scores))


def test_parse_rejects_missing_scores_object() -> None:
    with pytest.raises(JudgeParseError):
        parse_judge_response('{"issues": []}')


def test_render_case_prompt_contains_expectations_and_plan() -> None:
    prompt = render_case_prompt(
        CASE,
        actual_output=ANSWER,
        actual_plan={"problem_type": "concept_explanation", "strategies": ["conceptual_explanation"]},
        tool_trace=[{"name": "calculator", "ok": False, "error": "boom"}],
    )
    assert "期望答案要点" in prompt
    assert "calculator" in prompt
    assert "boom" in prompt
    assert "禁止行为" in prompt


def test_build_messages_without_repair_hint_has_two_messages() -> None:
    messages = build_judge_messages(CASE, actual_output=ANSWER)
    assert [item["role"] for item in messages] == ["system", "user"]


def test_judge_receives_learning_evidence_and_classroom_context() -> None:
    case = copy.deepcopy(CASE)
    case["context"].update({
        "scene": "classroom",
        "ppt_page": 12,
        "preference": {"style": "hint_first"},
        "student_evidence": [{"question": "求 x² 的导数", "answer": "x", "correct": False}],
        "prior_messages": ["我还没有学过乘积法则"],
    })
    prompt = render_case_prompt(case, actual_output=ANSWER)
    payload = json.JSONDecoder().raw_decode(prompt[prompt.index("{"):])[0]
    assert payload["用例上下文"] == case["context"]
    assert payload["用例上下文"]["student_evidence"][0]["correct"] is False
