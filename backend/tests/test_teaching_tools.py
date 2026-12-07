"""第五轮 S2：教学工具（例题生成、答案质量检查）测试。

模型生成使用可替换的 ``_generate_items``，避免单测依赖外部网络；
真实模型链路在第六阶段端到端验证。
"""

from __future__ import annotations

import asyncio

import pytest

from app.core.config import settings
from tests.test_knowledge_tool_gap import _runtime, env, imported  # noqa: F401


def _macro_point(imported: dict) -> dict:
    return next(item for item in imported["points"] if "宏观" in item["name"])


def test_exercise_generation_grounded_and_traceable(
    imported: dict, monkeypatch
) -> None:
    from app.tools.builtin import exercise_generate

    async def fake_generate(**kwargs):
        assert kwargs["sources"]
        return (
            [
                {
                    "question": "请结合总需求与总供给说明宏观经济学的研究对象。",
                    "steps": ["先写出总需求定义", "再说明总供给"],
                    "answer": "围绕总量关系展开分析。",
                    "source_refs": ["s1"],
                    "difficulty": "basic",
                }
            ],
            "fake-model",
            {"prompt_tokens": 11, "completion_tokens": 22},
        )

    monkeypatch.setattr(exercise_generate, "_generate_items", fake_generate)
    monkeypatch.setattr(settings, "deepseek_api_key", "test-key")

    point = _macro_point(imported)
    with _runtime(imported["student_conv_id"]):
        result = asyncio.run(
            exercise_generate._handler(
                {"kind": "example", "knowledge_point_id": point["id"], "count": 1}
            )
        )

    assert result["generated"] is True
    assert result["generated_by_model"] is True
    assert result["model"] == "fake-model"
    assert result["usage"]["prompt_tokens"] == 11
    assert result["items"][0]["source_refs"] == ["s1"]
    assert result["items"][0]["sources"][0]["title"]
    assert result["sources"]


def test_exercise_generation_drops_unknown_source_refs(
    imported: dict, monkeypatch
) -> None:
    from app.tools.builtin import exercise_generate

    async def fake_generate(**kwargs):
        return (
            [
                {
                    "question": "这是一道引用了不存在来源的题目，必须被丢弃。",
                    "steps": [],
                    "answer": "不应出现",
                    "source_refs": ["s99"],
                }
            ],
            "fake-model",
            {"prompt_tokens": 1, "completion_tokens": 1},
        )

    monkeypatch.setattr(exercise_generate, "_generate_items", fake_generate)
    monkeypatch.setattr(settings, "deepseek_api_key", "test-key")

    point = _macro_point(imported)
    with _runtime(imported["student_conv_id"]):
        result = asyncio.run(
            exercise_generate._handler(
                {"kind": "practice", "knowledge_point_id": point["id"]}
            )
        )

    assert result["generated"] is False
    assert result["reason"] == "no_grounded_items"
    assert result["items"] == []
    assert result["warnings"]


def test_exercise_generation_refuses_without_grounding(imported: dict) -> None:
    from app.tools.builtin import exercise_generate

    with _runtime(imported["student_conv_id"]):
        result = asyncio.run(
            exercise_generate._handler(
                {"kind": "example", "topic": "量子纠缠的贝尔不等式"}
            )
        )

    assert result["generated"] is False
    assert result["reason"] == "no_grounding"
    assert result["unknown"] is True
    assert result["sources"] == []


def test_exercise_generation_rejects_other_course_teacher(imported: dict) -> None:
    from app.tools.builtin import exercise_generate

    with _runtime(imported["other_teacher_conv_id"]):
        result = asyncio.run(
            exercise_generate._handler(
                {
                    "kind": "example",
                    "course_id": imported["course_id"],
                    "topic": "宏观经济学",
                }
            )
        )

    assert result["ok"] is False
    assert result["reason"] == "course_forbidden"


def test_exercise_generation_reports_unconfigured_model(
    imported: dict, monkeypatch
) -> None:
    from app.tools.builtin import exercise_generate

    monkeypatch.setattr(settings, "deepseek_api_key", "")
    # Both supported configurations must be isolated from the developer's .env.
    monkeypatch.setattr(settings, "ark_api_key", "")

    point = _macro_point(imported)
    with _runtime(imported["student_conv_id"]):
        result = asyncio.run(
            exercise_generate._handler(
                {"kind": "example", "knowledge_point_id": point["id"]}
            )
        )

    assert result["ok"] is False
    assert result["reason"] == "model_not_configured"
    assert result["sources"]


def test_answer_quality_check_finds_missing_citation() -> None:
    from app.tools.builtin.answer_quality_check import _handler

    result = asyncio.run(
        _handler(
            {
                "answer": (
                    "宏观经济学认为总需求曲线向右下方倾斜，这是由价格水平与"
                    "总支出之间的关系决定的，属于知识性陈述。"
                )
            }
        )
    )

    assert result["status"] == "issues_found"
    codes = {issue["code"] for issue in result["report"]["issues"]}
    assert "knowledge_citation_missing" in codes


def test_answer_quality_check_passes_with_source_marker() -> None:
    from app.tools.builtin.answer_quality_check import _handler

    result = asyncio.run(
        _handler(
            {
                "answer": (
                    "根据课程教材第 12 页，总需求曲线向右下方倾斜。"
                    "来源：《宏观经济学》课程资料。"
                )
            }
        )
    )

    assert result["status"] == "passed"
    assert result["issue_count"] == 0


def test_answer_quality_check_detects_duplicate_messages() -> None:
    from app.tools.builtin.answer_quality_check import _handler

    same = "这是完全相同的一段解释，用来检验重复内容检测是否真实生效。" * 2
    result = asyncio.run(
        _handler(
            {
                "messages": [
                    {"id": "m1", "message_type": "response", "content": same},
                    {"id": "m2", "message_type": "response", "content": same},
                ],
                "checks": ["no_duplicate"],
            }
        )
    )

    assert result["status"] == "issues_found"
    assert any(
        issue["code"] == "redundant_response" for issue in result["report"]["issues"]
    )


def test_answer_quality_check_validates_citation_pages() -> None:
    from app.tools.builtin.answer_quality_check import _handler

    result = asyncio.run(
        _handler(
            {
                "answer": "根据课件内容 [p99]，这里给出结论。来源：课件。",
                "available_pages": [1, 2, 3],
                "checks": ["no_hallucination"],
            }
        )
    )

    assert result["status"] == "issues_found"
    assert result["report"]["checks"][0]["issues"][0]["code"] == "artifact_invalid"


def test_answer_quality_check_marks_depth_match_skipped() -> None:
    from app.tools.builtin.answer_quality_check import _handler

    result = asyncio.run(
        _handler(
            {
                "answer": "来源：课程教材。这里是一段足够长的解释，用于检查深度项。",
                "checks": ["depth_match"],
            }
        )
    )

    assert result["status"] == "passed"
    assert result["skipped_checks"] == ["depth_match"]
    assert result["report"]["checks"][0]["status"] == "skipped"


def test_answer_quality_check_rejects_empty_input() -> None:
    from app.tools.builtin.answer_quality_check import _handler

    with pytest.raises(ValueError):
        asyncio.run(_handler({}))
