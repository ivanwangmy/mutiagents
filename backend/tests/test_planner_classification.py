"""第六轮修复：问题分类回归测试（真实暴露过的误判）。"""

from __future__ import annotations

import pytest

from app.services.teaching_planner import classify_problem_type

CASES = [
    ("商务数据分析的先修课程是什么？", ["商务数据分析"], "concept_explanation"),
    ("描述统计和推断统计有什么区别？", ["商务数据分析"], "concept_explanation"),
    ("什么是多重共线性？它为什么会让回归系数的标准误变大？", [], "concept_explanation"),
    ("请解释回归测试里版本对比的作用，以及什么情况算退化。", [], "concept_explanation"),
    ("企业是否应该通过降价换取销量增长？", [], "argumentation"),
    ("企业是否应该涨价？请几位老师分别谈谈看法。", [], "argumentation"),
    ("消费者剩余是什么意思？", [], "concept_explanation"),
    ("定积分和曲线下的面积是什么关系？", [], "concept_explanation"),
    ("这份销售数据应该用回归还是描述统计，怎么分析？", ["商务数据分析"], "data_analysis"),
    ("用企业案例说明边际成本定价。", [], "case_analysis"),
    ("用校园咖啡店案例讲讲定价，最好有不同角色的分析。", [], "case_analysis"),
    ("请用表格对比描述统计和推断统计，列出使用场景。", ["商务数据分析"], "data_analysis"),
    ("画出需求曲线，并解释曲线斜率的经济含义。", [], "graphical_analysis"),
    ("请给出需求曲线的图形说明，标注坐标轴和移动方向。", [], "graphical_analysis"),
    ("Python 基础对商务数据分析课程有什么作用？", ["商务数据分析"], "concept_explanation"),
    ("高等数学的导数和微观经济学的边际成本之间有什么联系？", [], "cross_course_transfer"),
    ("概率论与数理统计 B 和商务数据分析之间有什么联系？", ["商务数据分析"], "cross_course_transfer"),
    ("快考试了，帮我复习概率论的重点并出几道练习题。", [], "review_practice"),
    ("帮我算一下 f(x)=3x^2 在 x=2 处的导数值。", [], "calculation"),
    ("写个 Python 脚本读取 CSV 并统计均值。", [], "code_practice"),
]


@pytest.mark.parametrize(("question", "course_names", "expected"), CASES)
def test_classification_regressions(question: str, course_names: list[str], expected: str) -> None:
    actual, _fallback = classify_problem_type(
        question, scene="discussion", course_names=course_names
    )
    assert actual == expected


def test_course_name_is_stripped_before_keyword_matching() -> None:
    # 课程名包含「数据分析」时，不能把先修类问题判成 data_analysis。
    actual, fallback = classify_problem_type(
        "商务数据分析的先修课程是什么？",
        scene="discussion",
        course_names=["商务数据分析"],
    )
    assert actual == "concept_explanation"
    assert fallback is False
