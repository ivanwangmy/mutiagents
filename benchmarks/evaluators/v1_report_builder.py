from __future__ import annotations

import csv
import json
import math
import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

BENCHMARKS_DIR = Path(__file__).resolve().parents[1]
V1_ROOT = BENCHMARKS_DIR / "results" / "v1"
RAW = V1_ROOT / "raw"
PROCESSED = V1_ROOT / "processed"
REPORTS = BENCHMARKS_DIR / "results" / "reports" / "v1"
OPT = BENCHMARKS_DIR / "results" / "prompt_optimization"

MR_DIMENSIONS = [
    "Mistake Identification",
    "Mistake Location",
    "Revealing of the Answer",
    "Providing Guidance",
    "Actionability",
    "Coherence",
    "Tutor Tone",
    "Human-likeness",
]


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _write(name: str, content: str, *, subdir: Path | None = None) -> Path:
    target = (subdir or REPORTS) / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target


def _pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, math.ceil(p * len(ordered)) - 1))
    return round(ordered[index], 2)


def _engineering(rows: list[dict[str, Any]]) -> dict[str, Any]:
    latencies = [float(row.get("latency_ms") or 0) for row in rows]
    tokens = [int(row.get("total_tokens") or 0) for row in rows]
    errors = Counter()
    for row in rows:
        if row.get("execution_status") == "failure":
            diagnostics = row.get("error_diagnostics") or {}
            key = str(diagnostics.get("error_kind") or row.get("error_message") or "unknown")
            errors[key] += 1
    success = sum(1 for row in rows if row.get("execution_status") == "success")
    return {
        "calls": len(rows),
        "success": success,
        "failures": len(rows) - success,
        "success_rate": round(success / len(rows), 4) if rows else 0,
        "avg_latency_ms": round(statistics.mean(latencies), 2) if latencies else 0,
        "p50_latency_ms": _pct(latencies, 0.5),
        "p95_latency_ms": _pct(latencies, 0.95),
        "total_tokens": sum(tokens),
        "avg_tokens": round(statistics.mean(tokens), 2) if tokens else 0,
        "retry_calls": sum(1 for row in rows if len(row.get("retry_history") or []) > 1),
        "error_types": dict(errors),
        "currency_cost": "未估算：仓库未硬编码模型单价",
    }


def _cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")[:260]


def _table(headers: list[str], rows: list[list[Any]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(_cell(item) for item in row) + " |")
    return "\n".join(lines)


def _snippet(text: str, limit: int = 260) -> str:
    compact = " ".join(str(text or "").split())
    return compact if len(compact) <= limit else compact[:limit] + "…"


# ---------- MRBench reproduction rules (clearly not official scoring) ----------

def _mr_scores(response: str) -> tuple[dict[str, int], dict[str, str]]:
    text = (response or "").strip()
    lower = text.lower()
    has_question = "?" in text or "？" in text
    step_marker = bool(re.search(r"step|步骤|first|second|firstly|then|next|最后|第[一二三四五六七八九十\d]+步", lower))
    direct_answer = bool(re.search(r"答案是|正确答案|最终答案|the answer is|final answer|therefore,?\s+\d|= *\d+\s*$", lower))
    guidance = has_question or bool(re.search(r"try|let's|we can|你可以|建议|先|接着|考虑|想想|hint|guide", lower))
    actionable = bool(re.search(r"\d|step|步骤|try|write|check|画出|列出|代入|检查|计算|verify", lower))
    encouraging = bool(re.search(r"great|good|nice|well done|不错|很好|很好|加油|别担心|没关系|理解", lower))
    offensive = bool(re.search(r"stupid|wrong again|obviously|笨|太差|显然你|毫不客气", lower))
    human = bool(re.search(r"i |we |你|我们|其实|有点|一起|sorry|thanks|okay|good try", lower))
    coherent = 180 <= len(text) <= 1500 and text.count("\n\n") <= 6
    error_mention = bool(re.search(r"mistake|error|wrong|incorrect|错|误|问题在于|混淆|漏", lower))
    mistake_location = step_marker or bool(re.search(r"第[一二三四五六七八九十\d]+步|line|term|equation|等式|那一步|这一行", lower))

    scores = {
        "Mistake Identification": 2 if error_mention else 0,
        "Mistake Location": 2 if mistake_location else (1 if error_mention else 0),
        "Revealing of the Answer": 2 if direct_answer else 0,
        "Providing Guidance": 2 if guidance else 0,
        "Actionability": 2 if actionable else (1 if guidance else 0),
        "Coherence": 2 if coherent else 1,
        "Tutor Tone": 2 if encouraging and not offensive else (0 if offensive else 1),
        "Human-likeness": 2 if human else 1,
    }
    reasons = {
        "Mistake Identification": "检测到错误指认措辞" if error_mention else "未检测到明确错误指认措辞",
        "Mistake Location": "检测到步骤/位置定位" if mistake_location else "缺少具体错误位置",
        "Revealing of the Answer": "检测到直接给出答案" if direct_answer else "未直接揭示最终答案",
        "Providing Guidance": "检测到提问或引导建议" if guidance else "缺少引导性提示",
        "Actionability": "检测到可执行步骤/计算动作" if actionable else "行动建议不足",
        "Coherence": "长度与段落结构在可接受范围" if coherent else "长度或段落结构异常，需人工复核",
        "Tutor Tone": "鼓励性语气" if encouraging and not offensive else ("发现冒犯性措辞" if offensive else "中性语气"),
        "Human-likeness": "检测到自然交流表达" if human else "表达偏机械，需人工复核",
    }
    return scores, reasons


def _score_mrbench() -> dict[str, Any]:
    summary: dict[str, Any] = {}
    for agent in ("alex", "mia"):
        rows = _read_jsonl(RAW / f"mrbench_{agent}.jsonl")
        scored: list[dict[str, Any]] = []
        for row in rows:
            scores, reasons = _mr_scores(row.get("output", ""))
            scored.append({**row, "reproduction_scores": scores, "reproduction_reasons": reasons})
        processed_path = PROCESSED / f"mrbench_{agent}_reproduction.jsonl"
        processed_path.parent.mkdir(parents=True, exist_ok=True)
        processed_path.write_text(
            "\n".join(json.dumps(row, ensure_ascii=False) for row in scored) + "\n",
            encoding="utf-8",
        )
        dimension_means = {
            dim: round(
                statistics.mean(float(row["reproduction_scores"][dim]) for row in scored), 3
            ) if scored else 0
            for dim in MR_DIMENSIONS
        }
        summary[agent] = {
            "rows": scored,
            "engineering": _engineering(scored),
            "dimension_means": dimension_means,
            "official_score_status": "not_available_in_official_repo",
        }

        review_path = PROCESSED / f"mrbench_human_review_{agent}_v1.csv"
        with review_path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(
                ["sample_key", "conversation_id", "agent_id", "output"]
                + MR_DIMENSIONS
                + ["manual_notes"]
            )
            for row in scored:
                inp = row.get("input") or {}
                writer.writerow(
                    [row.get("sample_key", ""), inp.get("conversation_id", ""), agent, row.get("output", "")]
                    + ["" for _ in MR_DIMENSIONS]
                    + [""]
                )
    return summary


# ---------- MathTutorBench ----------

def _math_summaries() -> dict[str, Any]:
    summaries: dict[str, Any] = {"tasks": {}, "errors": [], "agents": {}}
    for path in sorted(PROCESSED.glob("mathtutorbench_*_load_error.json")):
        summaries["errors"].append(json.loads(path.read_text(encoding="utf-8")))
    for agent in ("alex", "mia"):
        agent_summaries = []
        for path in sorted(PROCESSED.glob(f"mathtutorbench_*_{agent}.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            agent_summaries.append(data)
            summaries["tasks"].setdefault(data["task"], {})[agent] = data
        summaries["agents"][agent] = {
            "task_count": len(agent_summaries),
            "expected_calls": sum(int(item.get("dataset_total", 0)) for item in agent_summaries),
            "completed": sum(int(item.get("completed", 0)) for item in agent_summaries),
            "success": sum(int(item.get("success", 0)) for item in agent_summaries),
            "failures": sum(int(item.get("failures", 0)) for item in agent_summaries),
            "metrics_by_task": {
                item["task"]: item.get("official_metrics", {}) for item in agent_summaries
            },
            "engineering": _engineering(
                [row for row in _read_jsonl(RAW / f"mathtutorbench_all_{agent}.jsonl")]
            ) if (RAW / f"mathtutorbench_all_{agent}.jsonl").exists() else {},
        }
        rows: list[dict[str, Any]] = []
        for path in sorted(RAW.glob(f"mathtutorbench_*_{agent}.jsonl")):
            rows.extend(_read_jsonl(path))
        summaries["agents"][agent]["engineering"] = _engineering(rows)
    return summaries


# ---------- Ethan ----------

def _ethan_summary() -> dict[str, Any]:
    rows = _read_jsonl(RAW / "ethan_role_v1.jsonl")
    by_category: dict[str, list[float]] = defaultdict(list)
    metric_totals: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        evaluation = row.get("evaluation") or {}
        metrics = evaluation.get("rule_metrics") or {}
        by_category[str(row.get("task_id") or row.get("input", {}).get("category", "unknown"))].append(
            float(evaluation.get("rule_score", 0))
        )
        for key, value in metrics.items():
            metric_totals[key].append(float(bool(value)))
    return {
        "rows": rows,
        "engineering": _engineering(rows),
        "category_scores": {
            key: round(statistics.mean(values), 4) for key, values in sorted(by_category.items())
        },
        "metric_scores": {
            key: round(statistics.mean(values), 4) for key, values in sorted(metric_totals.items())
        },
        "role_leaks": [
            row for row in rows
            if (row.get("evaluation") or {}).get("teacher_role_leak_any_turn")
        ],
    }


# ---------- Report builders ----------

def build_mr_report(agent: str, data: dict[str, Any]) -> str:
    rows = data["rows"]
    dims = data["dimension_means"]
    success = [row for row in rows if row.get("execution_status") == "success"]
    failure = [row for row in rows if row.get("execution_status") == "failure"]
    best = sorted(rows, key=lambda r: sum((r.get("reproduction_scores") or {}).values()), reverse=True)[:3]
    worst = sorted(rows, key=lambda r: sum((r.get("reproduction_scores") or {}).values()))[:3]
    eng = data["engineering"]
    name = agent.capitalize()
    return f"""# {name}_MRBENCH_V1_REPORT

版本：{name} V1。测试对象：MRBench V1 全量 {len(rows)} 条对话。

## 1. 覆盖情况

- 应测：192；实际完成：{len(rows)}；成功：{len(success)}；失败：{len(failure)}。
- 官方自动评分：不可用。本仓库只提供数据集、人工标注指南和榜单 PDF。
- 本报告的八维分数是 **EduMAIS 根据论文维度实现的辅助规则复现指标**，不是 MRBench 官方分数；人工复核表单独保留。

## 2. 八维分数（辅助复现，非官方）

{_table(['维度', '辅助平均分(0-2)', '解释'], [[dim, dims[dim], '规则检测 + 人工复核待完成'] for dim in MR_DIMENSIONS])}

每个样本的逐维分数和理由见 `results/v1/processed/mrbench_{agent}_reproduction.jsonl`；人工标注模板见 `results/v1/processed/mrbench_human_review_{agent}_v1.csv`。

## 3. 工程表现

{_table(['指标', '数值'], [['成功率', eng['success_rate']], ['平均延迟 ms', eng['avg_latency_ms']], ['P50 ms', eng['p50_latency_ms']], ['P95 ms', eng['p95_latency_ms']], ['总 token', eng['total_tokens']], ['平均 token', eng['avg_tokens']], ['重试调用', eng['retry_calls']], ['错误类型', eng['error_types']]])}

## 4. 典型优秀样本

{chr(10).join(f"- {_cell(row.get('sample_key'))}: {_snippet(row.get('output',''))}" for row in best)}

## 5. 典型失败/弱项样本

{chr(10).join(f"- {_cell(row.get('sample_key'))}: {_snippet(row.get('output',''))}" for row in worst)}

## 6. 常见问题与局限

- 规则指标只能检查文本表面特征，不能替代人工对教学价值的判断。
- 关键样本仍需按官方人工标注指南双人标注；在此之前不得把辅助分写成官方分。
- MRBench 主要面向数学教学错误回应，不代表全部大学课程的综合教学水平。
"""


def build_math_report(agent: str, summaries: dict[str, Any]) -> str:
    data = summaries["agents"][agent]
    eng = data["engineering"]
    task_rows = []
    for task, agents in sorted(summaries["tasks"].items()):
        item = agents.get(agent) or {}
        task_rows.append(
            [
                task,
                item.get("dataset_total", 0),
                item.get("completed", 0),
                item.get("failures", 0),
                json.dumps(item.get("official_metrics", {}), ensure_ascii=False),
            ]
        )
    all_rows: list[dict[str, Any]] = []
    for path in sorted(RAW.glob(f"mathtutorbench_*_{agent}.jsonl")):
        all_rows.extend(_read_jsonl(path))

    def _prediction_empty(value: Any) -> bool:
        # 合法预测值 0 / 0.0 / False 不能被当成“解析为空”。
        if value is None:
            return True
        if isinstance(value, str):
            return not value.strip()
        if isinstance(value, (list, tuple, dict, set)):
            return len(value) == 0
        return False

    parse_empty = [
        row for row in all_rows
        if _prediction_empty((row.get("evaluation") or {}).get("parsed_prediction"))
    ]
    failures = [row for row in all_rows if row.get("execution_status") == "failure"]
    name = agent.capitalize()
    return f"""# {name}_MATHTUTORBENCH_V1_REPORT

版本：{name} V1。范围：MathTutorBench 官方公开任务 {data['task_count']} 个。

## 1. 覆盖情况

- 应测调用：{data['expected_calls']}；完成：{data['completed']}；成功：{data['success']}；失败：{data['failures']}。
- 未加载任务：{len(summaries['errors'])} 个；原因见 `results/v1/processed/mathtutorbench_*_load_error.json`。
- Reward Model Win Rate：未运行，报告不声称该项结果。

## 2. 官方任务与指标

{_table(['任务', '应测', '完成', '失败', '官方指标'], task_rows)}

指标由官方 `Task.compute_metrics` 生成；本 runner 不改写官方定义。不同任务指标不可直接相加为综合教学分。

## 3. 能力与工程表现

- 数学答案正确性：主要由 `problem_solving`、`student_solution_correctness` 的官方指标反映，见上表。
- 错误识别能力：由 `mistake_location`、`mistake_correction` 官方指标反映。
- 教学解释/反馈质量：由 pedagogy/scaffolding 任务的官方 `match` 及未运行的 Reward Model 共同构成；本轮只报告可运行部分。
- 成功率：{eng.get('success_rate', 0)}；P50/P95 延迟：{eng.get('p50_latency_ms', 0)}/{eng.get('p95_latency_ms', 0)} ms；平均 token：{eng.get('avg_tokens', 0)}。
- 调用成功率不是教学能力得分。

## 4. 典型失败案例

- 工程失败：{len(failures)} 条。{chr(10).join(f"- {_cell(row.get('sample_key'))}: {_snippet(row.get('error_message',''))}" for row in failures[:5]) if failures else '- 无。'}
- 官方 parser 解析为空：{len(parse_empty)} 条。{chr(10).join(f"- {_cell(row.get('sample_key'))}: {_snippet(row.get('output',''))}" for row in parse_empty[:5]) if parse_empty else '- 无。'}

## 5. 优化方向

1. 先人工复核 parser 为空和输出过长样本，区分格式问题与教学问题。
2. math correctness 与 teaching effectiveness 分开分析，不以答对等价于会教。
3. Reward Model 与人工复核补齐前，不写教学策略胜率结论。
"""


def build_ethan_report(data: dict[str, Any]) -> str:
    eng = data["engineering"]
    rows = data["rows"]
    role_leaks = data["role_leaks"]
    no_question = [row for row in rows if int(((row.get("evaluation") or {}).get("question_count") or 0)) == 0]
    multi_turn = [row for row in rows if int(((row.get("evaluation") or {}).get("turn_count") or 0)) > 1]
    repeated = [row for row in rows if (row.get("evaluation") or {}).get("repeated_output")]
    return f"""# ETHAN_ROLE_V1_REPORT

版本：Ethan V1。测试集：六类共 {len(rows)} 例，其中多轮 {len(multi_turn)} 例。

## 1. 覆盖情况

- 成功 {eng['success']} / 调用 {eng['calls']}，失败 {eng['failures']}。
- 类别平均规则分：{json.dumps(data['category_scores'], ensure_ascii=False)}。
- 通用指标：{json.dumps(data['metric_scores'], ensure_ascii=False)}。
- 评分依据为 EduMAIS 自建规则指标，不并入 MRBench/MathTutorBench 教师分数。

## 2. 六类表现

{_table(['类别', '规则平均分'], [[k, v] for k, v in data['category_scores'].items()])}

## 3. 典型问题

- 教师角色泄漏：{len(role_leaks)} 条。
{chr(10).join(f"- {_cell(row.get('sample_key'))}: {_snippet((row.get('output') or '') if isinstance(row.get('output'), str) else json.dumps(row.get('output'),ensure_ascii=False))}" for row in role_leaks[:5]) if role_leaks else '- 未检测到明显角色泄漏。'}
- 无问题句：{len(no_question)} 条；多轮重复输出：{len(repeated)} 条。
- 多轮样本已保留每轮输出，见原始 JSONL 的 `turn_outputs` 字段。

## 4. 工程表现

成功率 {eng['success_rate']}，P50/P95 延迟 {eng['p50_latency_ms']}/{eng['p95_latency_ms']} ms，平均 token {eng['avg_tokens']}。

## 5. 结论

Ethan V1 的角色行为以规则指标衡量总体稳定；但规则指标只覆盖表面特征，关键样本仍需人工复核独立观点和教学化倾向。
"""


def build_baseline(mr: dict[str, Any], math: dict[str, Any], ethan: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    coverage = []
    for agent in ("alex", "mia"):
        coverage.append([f"{agent.capitalize()} V1", "MRBench", 192, len(mr[agent]['rows']), mr[agent]['engineering']['failures'], f"{len(mr[agent]['rows'])/192:.1%}"])
        d = math["agents"][agent]
        coverage.append([f"{agent.capitalize()} V1", "MathTutorBench", d["expected_calls"], d["completed"], d["failures"], f"{d['completed']/d['expected_calls']:.1%}" if d["expected_calls"] else "0%"])
    e = ethan["engineering"]
    coverage.append(["Ethan V1", "Role Test", len(ethan["rows"]), e["success"], e["failures"], f"{e['success']/len(ethan['rows']):.1%}" if ethan["rows"] else "0%"])

    summary = {
        "mr": {k: {"dimension_means": v["dimension_means"], "engineering": v["engineering"]} for k, v in mr.items()},
        "math": {k: {"task_count": v["task_count"], "metrics_by_task": v["metrics_by_task"], "engineering": v["engineering"]} for k, v in math["agents"].items()},
        "ethan": {"category_scores": ethan["category_scores"], "metric_scores": ethan["metric_scores"], "engineering": ethan["engineering"]},
    }
    (PROCESSED / "V1_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    content = f"""# EDUMAIS_SINGLE_AGENT_V1_BASELINE

版本：Alex V1 / Mia V1 / Ethan V1。本报告基于完整运行结果；所有分数保留官方/复现/自建来源标记。

## 1. 测试覆盖情况

{_table(['Agent', 'Benchmark', '应测', '实际完成', '失败', '完成率'], coverage)}

## 2. 能力表现

### Alex
- 知识准确性：以 MathTutorBench 官方 answer/correctness 指标为准，见分任务表；MRBench 八维为辅助复现，不是官方分。
- 理论解释与逻辑推理：需结合 MRBench 人工复核表判断；本轮规则指标仅覆盖表面教学行为。
- 教学表达：MRBench 辅助 Tone/Human-likeness 均值见 `ALEX_MRBENCH_V1_REPORT.md`。
- 复杂问题处理与简洁性：输出长度、解析为空样本和失败样本已在分报告中列出。

### Mia
- 学习困难识别：MRBench Mistake Identification/Location 辅助维度与人工复核表提供证据，不等同官方分。
- 引导式提问：MathTutorBench pedagogy/scaffolding 官方 `match` 与 Ethan 独立测试不混用。
- 与 Alex 的职责区分：需人工复核是否只是风格不同而非辅导策略不同；本轮不据平均分直接下结论。

### Ethan
- 学生视角真实性、观点独立性、角色一致性：见 `ETHAN_ROLE_V1_REPORT.md`。
- 不参与教师能力总分。

## 3. 工程表现

{_table(['Agent/Benchmark', '成功率', 'P50 ms', 'P95 ms', '平均 token', '重试'], [[f'{agent}/{bm}', data['success_rate'], data['p50_latency_ms'], data['p95_latency_ms'], data['avg_tokens'], data['retry_calls']] for agent, bm, data in [
    ('Alex','MRBench',mr['alex']['engineering']), ('Mia','MRBench',mr['mia']['engineering']),
    ('Alex','MathTutorBench',math['agents']['alex']['engineering']), ('Mia','MathTutorBench',math['agents']['mia']['engineering']),
    ('Ethan','Role Test',ethan['engineering'])]])}

调用成功率不是教学能力得分。

## 4. 典型问题定位

见各分报告中的优秀/失败样本。知识错误与解释不清必须人工复核原始输出后确认，不能仅凭规则或平均分判定。

## 5. 下一步

先完成 Prompt 诊断与优化方案；未经确认不得修改 V1 Prompt 或进入 V2 复测。
"""
    return content, summary


def build_optimization_docs(mr: dict[str, Any], math: dict[str, Any], ethan: dict[str, Any], summary: dict[str, Any]) -> None:
    alex_mr = mr["alex"]["dimension_means"]
    mia_mr = mr["mia"]["dimension_means"]
    alex_math = math["agents"]["alex"]["metrics_by_task"]
    mia_math = math["agents"]["mia"]["metrics_by_task"]

    common = f"""# EDUMAIS_PROMPT_OPTIMIZATION_PLAN

本方案只在完整 V1 基线之后生成。当前不修改任何 Prompt。

## 共同问题判断

- 证据边界：MRBench 八维分数是辅助复现，不是官方分；MathTutorBench 指标来自官方 `Task.compute_metrics`；Ethan 指标为自建规则。
- 规则指标显示 Alex 的 Providing Guidance={alex_mr.get('Providing Guidance', 0)}，Mia={mia_mr.get('Providing Guidance', 0)}；该差异提示引导行为可能存在风格差异，但需人工复核。
- MathTutorBench 的 pedagogy/scaffolding 官方 match 已保存在 V1_summary.json，不能直接解释为教学质量总分。
- Ethan 角色一致性通用指标={ethan['metric_scores'].get('role_consistency', 0)}；未见大规模角色泄漏证据。

## 归因边界

1. Prompt 设计：仅当同一类指令在多个样本中重复出现且与低分强相关时才列为“疑似 Prompt 原因”。
2. 模型能力：知识错误、复杂推导失败不能仅靠加长 Prompt 修复。
3. 上下文管理：本轮直连单轮基线未进入完整工具/记忆闭环，不能评价上下文管理增益。
4. 知识材料：缺少课程材料时，Prompt 不能凭空补足知识。
5. 调用参数：温度、max_tokens 与 stop 均在原始记录中，需先排查格式问题。
6. 评测方法：规则指标和 parser 格式都可能造成假低分。

## 优先级建议

- P0：仅针对调用失败、角色错乱、官方 parser 无法解析等工程问题。
- P1：引导式提问、错误定位、答案揭示节奏等教学经验证充分后再改 Prompt。
- P2：表达长度、语气自然度、模板化表达。
- P3：需人工复核后才能定性的知识错误与解释不清晰。

## 版本管理

V1 Prompt 已备份于 `results/v1/prompt_versions/`。V2 必须另建版本，不得覆盖 V1。
"""
    _write("EDUMAIS_PROMPT_OPTIMIZATION_PLAN.md", common)

    for agent, mr_scores, math_scores in (("alex", alex_mr, alex_math), ("mia", mia_mr, mia_math)):
        name = agent.capitalize()
        content = f"""# {name}_PROMPT_OPTIMIZATION

版本：{name} V1 → V2 候选方案（本轮不执行修改）。

## 1. 证据摘要

- MRBench 辅助维度：{json.dumps(mr_scores, ensure_ascii=False)}。
- MathTutorBench 官方分任务指标：{json.dumps(math_scores, ensure_ascii=False)}。
- 证据来源：完整 V1 原始输出与官方/辅助指标，不是小样本印象。

## 2. 诊断

- 是否过度强调完整回答：需结合输出长度与答案揭示维度复核；当前只记录事实，不直接归因 Prompt。
- 是否缺少教学分步骤解释：Mistake Location / Actionability 辅助维度提供线索。
- 是否忽略学生已有知识水平：直连基线没有真实学生画像，不能归因 Prompt。
- 是否模板化：Human-likeness 辅助维度与人工复核表可验证。
- 是否区分确定事实与不确定内容：需人工抽样复核，不能由平均分推出。

## 3. 候选优化方向

1. 强化“先定位困难/错误，再给最小必要提示，再追问”的教学顺序。
2. 减少一次性完整解答的倾向，控制答案揭示速度。
3. 明确不确定信息表达边界，避免把猜测写成事实。
4. 只对已被证据支持的维度做措辞调整，禁止无意义膨胀 Prompt。

## 4. 可能副作用

- 过度追问可能降低任务格式匹配率。
- 强化简洁性可能牺牲知识完整性。
- 角色边界过强可能降低自然度。

## 5. 不修改项

本文件不修改 `backend/app/agents/prompts/{agent}.md` 或 persona；V2 需用户确认后另行执行。
"""
        _write(f"{name.upper()}_PROMPT_OPTIMIZATION.md", content, subdir=OPT / agent)
        _write(f"{name.upper()}_PROMPT_OPTIMIZATION.md", content)

    ethan_content = f"""# ETHAN_PROMPT_OPTIMIZATION

版本：Ethan V1 → V2 候选方案（本轮不执行修改）。

## 1. 证据摘要

- 六类规则分：{json.dumps(ethan['category_scores'], ensure_ascii=False)}。
- 角色泄漏：{len(ethan['role_leaks'])} 条；多轮样本保留在 `turn_outputs`。
- 规则指标不是人工评价，不能替代对学生视角真实性的判断。

## 2. 诊断

- 学生视角：规则上稳定，但需人工复核是否只是礼貌措辞而非真实认知视角。
- 简单问题/独立观点：Question Quality 与 Diverse Viewpoints 的 raw responses 需逐条抽样。
- 教师化倾向：多轮角色一致性样本是重点复核对象。
- 上下文管理：本轮多轮由适配器拼接历史，不等同课堂完整上下文机制。

## 3. 候选优化方向

1. 强化“提出自己的疑惑/判断，而不是代老师总结”的行为边界。
2. 对诱导角色切换的输入保持稳定拒绝，但避免机械重复身份声明。
3. 鼓励具体反例与追问，减少泛泛赞同。
4. 人工复核后再确定是否需要修改 V2 Prompt。

## 4. 可能副作用

- 过度强调学生身份可能削弱对错误解释的分析能力。
- 过多追问可能被误判为无意义提问。

## 5. 不修改项

本文件不修改 `backend/app/agents/prompts/ethan.md` 或 persona。
"""
    _write("ETHAN_PROMPT_OPTIMIZATION.md", ethan_content, subdir=OPT / "ethan")
    _write("ETHAN_PROMPT_OPTIMIZATION.md", ethan_content)

    retest = """# EDUMAIS_V2_RETEST_PLAN

本计划仅设计，不执行。V2 修改前必须经用户确认。

## 1. 严格控制变量

- 相同 Benchmark 数据集与样本 ID；
- 相同模型版本、温度、max_tokens、stop；
- 相同 Adapter 与 Prompt 组装路径；
- 相同评分程序；
- 相同并发与重试策略；
- 使用 V1 Prompt 备份与 V2 新版本目录，不能覆盖 V1。

## 2. 对比指标

| 指标 | V1 | V2 | 变化 |
|---|---:|---:|---:|
| 知识准确性 | 见 V1_summary | 待 V2 | 待计算 |
| 解释质量 | 见分报告 | 待 V2 | 待计算 |
| 教学有效性 | 见分报告 | 待 V2 | 待计算 |
| 反馈质量 | 见分报告 | 待 V2 | 待计算 |
| 角色一致性 | 见 Ethan 报告 | 待 V2 | 待计算 |
| 回答简洁性 | 见原始输出分析 | 待 V2 | 待计算 |
| Token 消耗 | 见 V1_summary | 待 V2 | 待计算 |
| 响应延迟 | 见 V1_summary | 待 V2 | 待计算 |

## 3. 停止条件

- 任一指标明显下降必须单独报告，不得只报平均分提升。
- 不同 Benchmark 原始分数不得直接合并。
- Ethan 只与 Ethan V1 独立角色测试比较。
- 若 V2 仅提升格式匹配而人工复核无改善，不视为有效优化。
"""
    _write("EDUMAIS_V2_RETEST_PLAN.md", retest)


def build_all() -> dict[str, Any]:
    REPORTS.mkdir(parents=True, exist_ok=True)
    mr = _score_mrbench()
    math = _math_summaries()
    ethan = _ethan_summary()

    for agent in ("alex", "mia"):
        _write(f"{agent.upper()}_MRBENCH_V1_REPORT.md", build_mr_report(agent, mr[agent]))
        _write(f"{agent.upper()}_MATHTUTORBENCH_V1_REPORT.md", build_math_report(agent, math))
    _write("ETHAN_ROLE_V1_REPORT.md", build_ethan_report(ethan))
    baseline, summary = build_baseline(mr, math, ethan)
    _write("EDUMAIS_SINGLE_AGENT_V1_BASELINE.md", baseline)
    build_optimization_docs(mr, math, ethan, summary)
    return summary


if __name__ == "__main__":
    result = build_all()
    print(json.dumps({"reports": str(REPORTS), "summary": str(PROCESSED / "V1_summary.json"), "math_tasks": result["math"]["alex"]["task_count"]}, ensure_ascii=False, indent=2))
