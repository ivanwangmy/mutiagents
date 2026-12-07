"""评测汇总与版本对比：分类得分、失败用例 diff、成本效率与回归判定。

判定口径（与 6.md 一致）：

- 任一类别平均分下降 **超过 5 分** → ``regression``；
- 出现**新增失败用例** → ``regression``；
- 两项都没有时，按总分变化判 ``improved`` / ``stable``。

blocked 用例不计入平均分，但会单独计数并在报告中列出，避免用“跳过”抬高成绩。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

REGRESSION_DROP = 5.0


def load_summary(path: str | Path | dict[str, Any]) -> dict[str, Any]:
    if isinstance(path, dict):
        return path
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _results(summary: dict[str, Any]) -> list[dict[str, Any]]:
    return list(summary.get("results") or [])


def outcome(result: dict[str, Any]) -> str:
    """passed / failed / blocked。blocked 是「未执行」，不等于失败。"""
    if str(result.get("status")) == "blocked":
        return "blocked"
    labels = result.get("failure_labels") or []
    if str(result.get("status")) in {"failed", "error"} or labels:
        return "failed"
    if str(result.get("judge_status")) == "judge_failed":
        return "failed"
    return "passed"


def score_of(result: dict[str, Any]) -> tuple[float | None, str]:
    """优先用独立模型评分；没有评分时退回规则分，并标明计分依据。"""
    if outcome(result) == "blocked":
        return None, "blocked"
    if str(result.get("status")) in {"failed", "error"}:
        return None, "operational_failure"
    judge = result.get("judge_score")
    if str(result.get("judge_status")) == "scored" and isinstance(judge, (int, float)):
        return float(judge), "judge"
    rule = result.get("rule_total_score")
    if isinstance(rule, (int, float)):
        return float(rule), "rule"
    return None, "none"


def _avg(values: list[float]) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), 2)


def _category_block(results: list[dict[str, Any]]) -> dict[str, Any]:
    attempts = [entry for item in results for entry in item.get("model_diagnostics", [])
                if entry.get("call_id") and entry.get("attempt")]
    calls: dict[str, list[dict[str, Any]]] = {}
    for entry in attempts:
        calls.setdefault(entry["call_id"], []).append(entry)
    final_attempts = [max(entries, key=lambda entry: entry["attempt"]) for entries in calls.values()]
    scores = [score for score in (score_of(item)[0] for item in results) if score is not None]
    rule_scores = [
        float(item["rule_total_score"])
        for item in results
        if isinstance(item.get("rule_total_score"), (int, float))
        and outcome(item) != "blocked"
        and str(item.get("status")) not in {"failed", "error"}
    ]
    judge_scores = [
        float(item["judge_score"])
        for item in results
        if isinstance(item.get("judge_score"), (int, float))
        and str(item.get("judge_status")) == "scored"
        and str(item.get("status")) not in {"failed", "error"}
    ]
    latencies = [
        float(item["latency_ms"])
        for item in results
        if isinstance(item.get("latency_ms"), (int, float))
        and outcome(item) != "blocked"
    ]
    prompt = [
        float(item.get("prompt_tokens") or 0)
        for item in results
        if outcome(item) != "blocked"
    ]
    completion = [
        float(item.get("completion_tokens") or 0)
        for item in results
        if outcome(item) != "blocked"
    ]
    tools = [
        float(item.get("tool_calls") or 0)
        for item in results
        if outcome(item) != "blocked"
    ]
    outcomes = [outcome(item) for item in results]
    return {
        "count": len(results),
        "passed": outcomes.count("passed"),
        "failed": outcomes.count("failed"),
        "blocked": outcomes.count("blocked"),
        "operational_failed": sum(str(item.get("status")) in {"failed", "error"} for item in results),
        "quality_failed": sum(item.get("status") == "completed" and bool(item.get("failure_labels")) for item in results),
        "model_attempts_observed": len(attempts),
        "model_calls_observed": len(calls),
        "model_calls_recovered": sum(entry["outcome"] == "success" and entry["attempt"] > 1 for entry in final_attempts),
        "model_calls_failed": sum(entry["outcome"] == "failed" for entry in final_attempts),
        "model_calls_cancelled": sum(entry["outcome"] == "cancelled" for entry in final_attempts),
        "operational_failure_reasons": {
            reason: sum(str(item.get("operational_failure_reason") or item.get("stop_reason") or "unknown") == reason for item in results
                        if str(item.get("status")) in {"failed", "error"})
            for reason in sorted({str(item.get("operational_failure_reason") or item.get("stop_reason") or "unknown") for item in results
                                  if str(item.get("status")) in {"failed", "error"}})
        },
        "execution_completed": sum(item.get("status") == "completed" for item in results),
        "execution_success_rate": (
            round(sum(item.get("status") == "completed" for item in results) /
                  sum(item.get("status") != "blocked" for item in results), 4)
            if any(item.get("status") != "blocked" for item in results) else None
        ),
        "avg_score": _avg(scores),
        "avg_rule_score": _avg(rule_scores),
        "avg_judge_score": _avg(judge_scores),
        "avg_latency_ms": _avg(latencies),
        "avg_prompt_tokens": _avg(prompt),
        "avg_completion_tokens": _avg(completion),
        "avg_tool_calls": _avg(tools),
    }


def summarize_run(summary: dict[str, Any]) -> dict[str, Any]:
    results = _results(summary)
    categories: dict[str, list[dict[str, Any]]] = {}
    for item in results:
        categories.setdefault(str(item.get("category") or "未分类"), []).append(item)
    per_category = {name: _category_block(items) for name, items in categories.items()}
    overall = _category_block(results)
    labels: dict[str, int] = {}
    for item in results:
        for label in item.get("failure_labels") or []:
            labels[str(label)] = labels.get(str(label), 0) + 1
    return {
        "mode": summary.get("mode"),
        "test_set_version": summary.get("test_set_version"),
        "generated_at": summary.get("generated_at"),
        "overall": overall,
        "categories": per_category,
        "failure_labels": dict(sorted(labels.items(), key=lambda kv: -kv[1])),
        "blocked_cases": sorted(
            item.get("case_id") for item in results if outcome(item) == "blocked"
        ),
    }


def _failed_ids(summary: dict[str, Any]) -> set[str]:
    return {
        str(item.get("case_id"))
        for item in _results(summary)
        if outcome(item) == "failed"
    }


def compare_runs(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    old_summary = summarize_run(old)
    new_summary = summarize_run(new)
    old_results = {str(item.get("case_id")): item for item in _results(old)}
    new_results = {str(item.get("case_id")): item for item in _results(new)}

    category_diffs: dict[str, Any] = {}
    regressed_categories: list[str] = []
    for name in sorted(set(old_summary["categories"]) | set(new_summary["categories"])):
        before = old_summary["categories"].get(name)
        after = new_summary["categories"].get(name)
        before_score = before["avg_score"] if before else None
        after_score = after["avg_score"] if after else None
        delta = (
            round(after_score - before_score, 2)
            if before_score is not None and after_score is not None
            else None
        )
        regressed = delta is not None and delta < -REGRESSION_DROP
        if regressed:
            regressed_categories.append(name)
        category_diffs[name] = {
            "old_avg": before_score,
            "new_avg": after_score,
            "delta": delta,
            "regressed": regressed,
            "old_count": before["count"] if before else 0,
            "new_count": after["count"] if after else 0,
            "old_blocked": before["blocked"] if before else 0,
            "new_blocked": after["blocked"] if after else 0,
        }

    new_failures = sorted(
        case_id
        for case_id, item in new_results.items()
        if outcome(item) == "failed"
        and (case_id not in old_results or outcome(old_results[case_id]) != "failed")
    )
    fixed = sorted(
        case_id
        for case_id, item in new_results.items()
        if outcome(item) == "passed"
        and case_id in old_results
        and outcome(old_results[case_id]) == "failed"
    )
    removed = sorted(set(old_results) - set(new_results))
    added = sorted(set(new_results) - set(old_results))

    old_overall = old_summary["overall"]["avg_score"]
    new_overall = new_summary["overall"]["avg_score"]
    overall_delta = (
        round(new_overall - old_overall, 2)
        if old_overall is not None and new_overall is not None
        else None
    )
    if regressed_categories or new_failures:
        verdict = "regression"
    elif (overall_delta is not None and overall_delta > 0) or fixed:
        verdict = "improved"
    else:
        verdict = "stable"

    old_basis = {score_of(item)[1] for item in _results(old)} - {"none", "blocked", "operational_failure"}
    new_basis = {score_of(item)[1] for item in _results(new)} - {"none", "blocked", "operational_failure"}
    return {
        "old": old_summary,
        "new": new_summary,
        "overall_delta": overall_delta,
        "categories": category_diffs,
        "regressed_categories": regressed_categories,
        "new_failures": new_failures,
        "fixed_cases": fixed,
        "added_cases": added,
        "removed_cases": removed,
        "cost": {
            "avg_latency_ms": {
                "old": old_summary["overall"]["avg_latency_ms"],
                "new": new_summary["overall"]["avg_latency_ms"],
            },
            "avg_prompt_tokens": {
                "old": old_summary["overall"]["avg_prompt_tokens"],
                "new": new_summary["overall"]["avg_prompt_tokens"],
            },
            "avg_completion_tokens": {
                "old": old_summary["overall"]["avg_completion_tokens"],
                "new": new_summary["overall"]["avg_completion_tokens"],
            },
            "avg_tool_calls": {
                "old": old_summary["overall"]["avg_tool_calls"],
                "new": new_summary["overall"]["avg_tool_calls"],
            },
        },
        "basis": {"old": sorted(old_basis), "new": sorted(new_basis)},
        "basis_mismatch": bool(old_basis and new_basis and old_basis != new_basis),
        "verdict": verdict,
    }


def _fmt(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:.2f}"
    return str(value)


def render_markdown(report: dict[str, Any]) -> str:
    single = report["verdict"] == "single_run"
    lines = [
        "# AGENT_REGRESSION_REPORT",
        "",
        f"- 判定结论：`{report['verdict']}`",
        f"- 新版本测试集：`{report['new'].get('test_set_version')}`（{report['new'].get('mode')}）",
    ]
    if not single:
        lines.append(
            f"- 旧版本测试集：`{report['old'].get('test_set_version')}`（{report['old'].get('mode')}）"
        )
        lines.append(f"- 总分变化：{_fmt(report['overall_delta'])}")
    lines.append(
        f"- 计分依据：old={report['basis']['old']} new={report['basis']['new']}"
        + ("（依据不一致，结论需人工复核）" if report["basis_mismatch"] else "")
    )
    lines.extend(
        [
            "",
            "## 1. 分类得分",
            "",
            "| 类别 | 旧均分 | 新均分 | 变化 | 是否退化 | 旧/新用例数 | 旧/新 blocked |",
            "|---|---:|---:|---:|---|---:|---:|",
        ]
    )
    for name, item in report["categories"].items():
        lines.append(
            f"| {name} | {_fmt(item['old_avg'])} | {_fmt(item['new_avg'])} | "
            f"{_fmt(item['delta'])} | {'是' if item['regressed'] else '否'} | "
            f"{item['old_count']}/{item['new_count']} | {item['old_blocked']}/{item['new_blocked']} |"
        )
    lines.extend(
        [
            "",
            "## 2. 失败用例变化",
            "",
            f"- {'本次失败' if single else '新增失败'}：{report['new_failures'] or '无'}",
        ]
    )
    if not single:
        lines.extend(
            [
                f"- 修复：{report['fixed_cases'] or '无'}",
                f"- 新增用例：{report['added_cases'] or '无'}",
                f"- 移除用例：{report['removed_cases'] or '无'}",
            ]
        )
    lines.extend(
        [
            "",
            "## 3. 成本与效率",
            "",
            "| 指标 | 旧版本 | 新版本 |",
            "|---|---:|---:|",
        ]
    )
    for name, value in report["cost"].items():
        lines.append(f"| {name} | {_fmt(value['old'])} | {_fmt(value['new'])} |")
    blocked_old = report["old"]["blocked_cases"]
    blocked_new = report["new"]["blocked_cases"]
    lines.extend(
        [
            "",
            "## 4. 未执行用例",
            "",
        ]
    )
    if not single:
        lines.append(f"- 旧版本 blocked：{blocked_old or '无'}")
    lines.extend(
        [
            f"- 新版本 blocked：{blocked_new or '无'}",
            "",
            "## 5. 结论",
            "",
        ]
    )
    if single:
        failed = report["new_failures"]
        lines.append(
            f"本次为单次运行报告，共 {report['new']['overall']['count']} 条用例，"
            f"失败 {len(failed)} 条"
            + (f"：{'、'.join(failed)}" if failed else "")
            + "；没有旧版本基线，不做回归判定。"
        )
    elif report["verdict"] == "regression":
        reasons = []
        if report["regressed_categories"]:
            reasons.append(f"类别退化：{'、'.join(report['regressed_categories'])}")
        if report["new_failures"]:
            reasons.append(f"新增失败：{'、'.join(report['new_failures'])}")
        lines.append("存在退化信号，不满足发布条件：" + "；".join(reasons) + "。")
    else:
        lines.append("未发现类别退化超过 5 分，也没有新增失败用例。")
    lines.extend(
        [
            "",
            "> blocked 用例不计入平均分；规则分与独立模型分依据不同，basis 不一致时必须人工复核。",
            "",
        ]
    )
    return "\n".join(lines)


def _parse(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="第六轮评测汇总与版本对比")
    parser.add_argument("--old", default=None, help="旧版本 summary.json")
    parser.add_argument("--new", required=True, help="新版本 summary.json")
    parser.add_argument("--output", default=None, help="输出 Markdown 路径")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    import sys

    args = _parse(list(argv) if argv is not None else sys.argv[1:])
    new_summary = load_summary(args.new)
    if args.old:
        report = compare_runs(load_summary(args.old), new_summary)
    else:
        summary = summarize_run(new_summary)
        report = {
            "verdict": "single_run",
            "old": {"test_set_version": None, "mode": None, "blocked_cases": []},
            "new": summary,
            "overall_delta": None,
            "categories": {
                name: {
                    "old_avg": None,
                    "new_avg": item["avg_score"],
                    "delta": None,
                    "regressed": False,
                    "old_count": 0,
                    "new_count": item["count"],
                    "old_blocked": 0,
                    "new_blocked": item["blocked"],
                }
                for name, item in summary["categories"].items()
            },
            "new_failures": sorted(
                item["case_id"]
                for item in _results(new_summary)
                if outcome(item) == "failed"
            ),
            "fixed_cases": [],
            "added_cases": [],
            "removed_cases": [],
            "cost": {
                name: {"old": None, "new": summary["overall"][name]}
                for name in (
                    "avg_latency_ms",
                    "avg_prompt_tokens",
                    "avg_completion_tokens",
                    "avg_tool_calls",
                )
            },
            "basis": {
                "old": [],
                "new": sorted(
                    {score_of(item)[1] for item in _results(new_summary)}
                    - {"none", "blocked"}
                ),
            },
            "basis_mismatch": False,
        }
    markdown = render_markdown(report)
    if args.output:
        Path(args.output).write_text(markdown, encoding="utf-8")
        print(f"已写入 {args.output}")
    else:
        print(markdown)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
