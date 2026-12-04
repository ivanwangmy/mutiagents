"""把结构化测试用例导出为 docs/AGENT_TEST_CASES.md。

文档由 JSON 用例生成，不手写，避免「文档与数据两套事实」。
运行：``python scripts/r6_export_test_cases.py``（在 backend 目录）。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, os.getcwd())

from evaluation.loader import dataset_summary, load_all_cases, load_cases_by_category
from evaluation.schema import CATEGORIES

OUTPUT = Path(__file__).resolve().parents[2] / "docs" / "AGENT_TEST_CASES.md"

DIFFICULTY_LABELS = {
    "basic": "基础",
    "intermediate": "进阶",
    "advanced": "高难",
}


def _cell(value: object) -> str:
    text = str(value).replace("|", "\\|").replace("\n", " ")
    return text if text else "-"


def _render(cases: list[dict]) -> str:
    summary = dataset_summary(cases)
    grouped = load_cases_by_category()
    lines: list[str] = [
        "# AGENT_TEST_CASES — Agent 测试集（第六轮）",
        "",
        "> 本文件由 `backend/scripts/r6_export_test_cases.py` 从 `backend/evaluation/cases/*.json` 生成，"
        "请勿手工编辑。修改用例请改 JSON 后重新生成。",
        "",
        "## 1. 概览",
        "",
        f"- 测试集版本：`{summary['version']}`",
        f"- 用例总数：{summary['total']}",
        f"- 难度分布：{_cell(summary['difficulties'])}",
        f"- 来源分布：{_cell(summary['sources'])}",
        "",
        "| 类别 | 用例数 | 第一阶段目标 | 数据文件 |",
        "|---|---:|---:|---|",
    ]
    from evaluation.loader import CASE_FILES

    for category, (_, minimum) in CATEGORIES.items():
        lines.append(
            f"| {category} | {summary['counts'].get(category, 0)} | {minimum} | "
            f"`backend/evaluation/cases/{CASE_FILES[category]}` |"
        )
    lines.extend(
        [
            "",
            "## 2. 用例清单",
            "",
            "| case_id | 难度 | 用户输入 | 期望问题类型 | 期望深度 | 期望 Agent | 期望产出 | 标签 |",
            "|---|---|---|---|---|---|---|---|",
        ]
    )
    for category in CATEGORIES:
        for case in grouped.get(category, []):
            lines.append(
                "| {case_id} | {difficulty} | {input} | {problem} | {depth} | {agents} | "
                "{artifacts} | {tags} |".format(
                    case_id=case["case_id"],
                    difficulty=DIFFICULTY_LABELS.get(case["difficulty"], case["difficulty"]),
                    input=_cell(case["user_input"]),
                    problem=_cell(case["expected_problem_type"]),
                    depth=_cell(case.get("expected_depth", "-")),
                    agents=_cell("、".join(case["expected_agents"])),
                    artifacts=_cell("、".join(case["expected_artifacts"])),
                    tags=_cell("、".join(case["tags"])),
                )
            )
    lines.append("")

    lines.extend(["## 3. 用例详情", ""])
    for category in CATEGORIES:
        lines.extend([f"### {category}", ""])
        for case in grouped.get(category, []):
            profile = case["course_profile"]
            lines.extend(
                [
                    f"#### {case['case_id']} {case['user_input']}",
                    "",
                    f"- 课程/章节/知识点：{profile.get('course')} / "
                    f"{profile.get('chapter', '-')} / {profile.get('knowledge_point', '-')}",
                    f"- 期望先修：{_cell('、'.join(case['expected_prerequisites']))}",
                    f"- 期望知识点：{_cell('、'.join(case['expected_knowledge_points']))}",
                    f"- 期望策略：{_cell('、'.join(case['expected_strategies']))}",
                    f"- 期望答案要点：{_cell('、'.join(case['expected_answer_points']))}",
                    f"- 禁止行为：{_cell('、'.join(case['forbidden_behaviors']))}",
                    f"- 评分权重：{_cell(case['scoring_rubric'])}",
                    f"- 复核状态：{case['review_status']}",
                    "",
                ]
            )
    lines.extend(
        [
            "## 4. 约定",
            "",
            "- 用例字段与 `docs/AGENT_EVALUATION_SPEC.md` 一致，缺失字段即非法，Harness 拒绝执行。",
            "- 标签 `no_course_material` 表示真实库缺少该课程教学内容；真实模式必须如实说明资料不足，"
            "不得编造教材内容或页码。",
            "- 标签 `requires_learning_evidence` 表示需要真实学习证据；没有证据时必须说明证据不足。",
            "- `scoring_rubric` 只用于独立模型评价的维度权重，规则评价单独记录，两者不混算。",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    cases = load_all_cases()
    content = _render(cases)
    OUTPUT.write_text(content, encoding="utf-8")
    print(f"已生成 {OUTPUT}（{len(cases)} 条用例）")


if __name__ == "__main__":
    main()
