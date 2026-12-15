from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import evaluators.v1_report_builder as rb

BENCHMARKS_DIR = Path(__file__).resolve().parents[1]
V1_ROOT = BENCHMARKS_DIR / "results" / "v1"
V2_ROOT = BENCHMARKS_DIR / "results" / "v2"
OUT = BENCHMARKS_DIR / "results" / "reports" / "v2"


def _load(root: Path) -> dict[str, Any]:
    """把报告生成器的路径常量临时指向指定 root，复用其汇总逻辑。"""
    rb.V1_ROOT = root
    rb.RAW = root / "raw"
    rb.PROCESSED = root / "processed"
    mr = rb._score_mrbench()
    math = rb._math_summaries()
    ethan = rb._ethan_summary()
    return {"mr": mr, "math": math, "ethan": ethan}


def _fmt(value: Any) -> str:
    if isinstance(value, float):
        return f"{value:.4f}"
    return str(value)


def _delta(before: Any, after: Any, higher_better: bool = True) -> str:
    try:
        b, a = float(before), float(after)
    except (TypeError, ValueError):
        return "—"
    d = a - b
    sign = "+" if d > 0 else ""
    improved = d > 0 if higher_better else d < 0
    tag = "↑" if improved else ("↓" if d != 0 else "=")
    return f"{sign}{d:.4f} {tag}"


def build_comparison(v1: dict[str, Any], v2: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append("# EDUMAIS_V1_V2_COMPARISON")
    lines.append("")
    lines.append("基于两份完整运行结果。所有指标保留来源标记：MathTutorBench 为官方 `compute_metrics`；MRBench 八维为辅助规则复现（非官方）；Ethan 为自建规则指标。V2 使用与 V1 相同的数据集、样本、模型版本、参数与评价标准。")
    lines.append("")

    # 覆盖情况
    lines.append("## 1. 覆盖情况")
    lines.append("")
    lines.append("| Agent | Benchmark | V1 完成/应测 | V2 完成/应测 | V1 失败 | V2 失败 |")
    lines.append("|---|---|---|---|---|---|")
    for agent in ("alex", "mia"):
        v1mr, v2mr = v1["mr"][agent], v2["mr"][agent]
        lines.append(
            f"| {agent.capitalize()} | MRBench | {len(v1mr['rows'])}/192 | {len(v2mr['rows'])}/192 | "
            f"{v1mr['engineering']['failures']} | {v2mr['engineering']['failures']} |"
        )
        d1 = v1["math"]["agents"][agent]
        d2 = v2["math"]["agents"][agent]
        lines.append(
            f"| {agent.capitalize()} | MathTutorBench | {d1['completed']}/{d1['expected_calls']} | "
            f"{d2['completed']}/{d2['expected_calls']} | {d1['failures']} | {d2['failures']} |"
        )
    e1, e2 = v1["ethan"]["engineering"], v2["ethan"]["engineering"]
    lines.append(f"| Ethan | Role Test | {e1['success']}/48 | {e2['success']}/48 | {e1['failures']} | {e2['failures']} |")
    lines.append("")

    # MathTutorBench 官方指标
    lines.append("## 2. MathTutorBench 官方指标对比")
    lines.append("")
    lines.append("不同任务指标不可直接相加为综合教学分；下表按任务逐项对比。")
    lines.append("")
    lines.append("| Agent | 任务 | 指标 | V1 | V2 | 变化 |")
    lines.append("|---|---|---|---|---|---|")
    for agent in ("alex", "mia"):
        m1 = v1["math"]["agents"][agent]["metrics_by_task"]
        m2 = v2["math"]["agents"][agent]["metrics_by_task"]
        for task in sorted(set(m1) | set(m2)):
            metrics = sorted(set((m1.get(task) or {})) | set((m2.get(task) or {})))
            for metric in metrics:
                b = (m1.get(task) or {}).get(metric)
                a = (m2.get(task) or {}).get(metric)
                lines.append(
                    f"| {agent.capitalize()} | {task} | {metric} | {_fmt(b) if b is not None else '—'} | "
                    f"{_fmt(a) if a is not None else '—'} | {_delta(b, a)} |"
                )
    lines.append("")

    # MRBench 辅助维度
    lines.append("## 3. MRBench 八维辅助复现对比（非官方）")
    lines.append("")
    lines.append("| Agent | 维度 | V1 | V2 | 变化 |")
    lines.append("|---|---|---|---|---|")
    for agent in ("alex", "mia"):
        d1 = v1["mr"][agent]["dimension_means"]
        d2 = v2["mr"][agent]["dimension_means"]
        for dim in rb.MR_DIMENSIONS:
            lines.append(
                f"| {agent.capitalize()} | {dim} | {_fmt(d1[dim])} | {_fmt(d2[dim])} | {_delta(d1[dim], d2[dim])} |"
            )
    lines.append("")

    # Ethan 自建规则
    lines.append("## 4. Ethan 独立角色测试对比（自建规则，仅与自身 V1 比）")
    lines.append("")
    lines.append("| 项目 | V1 | V2 | 变化 |")
    lines.append("|---|---|---|---|")
    c1, c2 = v1["ethan"]["category_scores"], v2["ethan"]["category_scores"]
    for cat in sorted(set(c1) | set(c2)):
        lines.append(f"| {cat} | {_fmt(c1.get(cat))} | {_fmt(c2.get(cat))} | {_delta(c1.get(cat), c2.get(cat))} |")
    m1, m2 = v1["ethan"]["metric_scores"], v2["ethan"]["metric_scores"]
    for metric in sorted(set(m1) | set(m2)):
        lines.append(f"| {metric} | {_fmt(m1.get(metric))} | {_fmt(m2.get(metric))} | {_delta(m1.get(metric), m2.get(metric))} |")
    lines.append(f"| 教师角色泄漏条数 | {len(v1['ethan']['role_leaks'])} | {len(v2['ethan']['role_leaks'])} | — |")
    lines.append("")

    # 工程表现
    lines.append("## 5. 工程表现对比")
    lines.append("")
    lines.append("| Agent/Benchmark | 指标 | V1 | V2 |")
    lines.append("|---|---|---|---|")
    pairs = [
        ("Alex/MRBench", v1["mr"]["alex"]["engineering"], v2["mr"]["alex"]["engineering"]),
        ("Mia/MRBench", v1["mr"]["mia"]["engineering"], v2["mr"]["mia"]["engineering"]),
        ("Alex/MathTutorBench", v1["math"]["agents"]["alex"]["engineering"], v2["math"]["agents"]["alex"]["engineering"]),
        ("Mia/MathTutorBench", v1["math"]["agents"]["mia"]["engineering"], v2["math"]["agents"]["mia"]["engineering"]),
        ("Ethan/Role", e1, e2),
    ]
    for label, a, b in pairs:
        for key in ("success_rate", "avg_latency_ms", "p95_latency_ms", "avg_tokens", "retry_calls"):
            lines.append(f"| {label} | {key} | {_fmt(a.get(key, 0))} | {_fmt(b.get(key, 0))} |")
    lines.append("")

    lines.append("## 6. 结论摘要")
    lines.append("")
    lines.append("**Ethan**：六类中四类提升（Viewpoint Challenge +0.109、Multi-turn Role Consistency +0.063、Diverse Viewpoints +0.047），一类持平，仅 Student Perspective -0.031；角色泄漏仍为 0。V2『具体化赞同/质疑、不替老师总结』的修改整体有效，多轮角色一致性弱项得到改善。")
    lines.append("")
    lines.append("**Mia**：教学类官方指标普遍提升（pedagogy_following +0.045、scaffolding_generation_hard +0.037、pedagogy_following_hard +0.025），数学正确性小幅提升；但错误定位 f1_macro -0.043、f1_weighted -0.015。引导强化有利于教学策略匹配，却伴随错误定位细分指标下降，需人工复核权衡。")
    lines.append("")
    lines.append("**Alex**：MRBench 辅助 Providing Guidance +0.386、socratic BLEU +0.022、solution_correctness 各项提升；但 scaffolding_generation match -0.041、pedagogy 两项各约 -0.02、mistake_correction accuracy -0.018。『引导优先』修改使引导行为与部分答案正确性指标上升，却未改善 scaffolding 的问句匹配率、反而略降，说明该弱项不能简单靠增加追问措辞解决，需进一步人工复核与更针对性设计。")
    lines.append("")
    lines.append("**共性副作用**：V2 平均 token 略升（约 +100～200/样本）、重试次数在 MathTutorBench 上升（Alex 0→1、Mia 2→6），MRBench 延迟小幅下降，Ethan 延迟略升。引导式措辞使生成更长、对调用稳定性更敏感，属需监控的运行成本变化。")
    lines.append("")
    lines.append("**总体判断**：V2 在 Ethan 角色行为与 Mia 教学策略上取得了有证据的改善，Alex 呈混合结果且 scaffolding 弱项未解决。不建议仅凭平均分宣布全面胜出；可接受 V2 作为候选版本，但 Alex 的引导修改应复核后再定稿。")
    lines.append("")
    lines.append("## 7. 使用边界")
    lines.append("")
    lines.append("- 提升与下降均已逐项列出；若某项提升伴随其他项下降，不得只看平均分。")
    lines.append("- Reward Model Win Rate 两版均未运行，不比较该项。")
    lines.append("- 不同 Benchmark 原始分数不得直接合并；Ethan 只与 Ethan V1 比。")
    lines.append("- 辅助规则指标与 parser 结果只反映文本表面特征，最终教学质量仍需人工复核原始输出。")
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    v1 = _load(V1_ROOT)
    v2 = _load(V2_ROOT)
    content = build_comparison(v1, v2)
    target = OUT / "EDUMAIS_V1_V2_COMPARISON.md"
    target.write_text(content, encoding="utf-8")
    print(json.dumps({"comparison": str(target), "chars": len(content)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
