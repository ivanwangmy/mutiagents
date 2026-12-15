from __future__ import annotations

import json
from pathlib import Path
from typing import Any

BENCHMARKS_DIR = Path(__file__).resolve().parents[1]
RESULTS_DIR = BENCHMARKS_DIR / "results"
REPORTS_DIR = RESULTS_DIR / "reports"


def _load_summary(tag: str, name: str) -> dict[str, Any] | None:
    path = RESULTS_DIR / "processed" / f"{name}_{tag}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _load_raw(tag: str, name: str) -> list[dict[str, Any]]:
    path = RESULTS_DIR / "raw" / f"{name}_{tag}.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")[:240]


def _table(headers: list[str], rows: list[list[Any]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(_cell(item) for item in row) + " |")
    return "\n".join(lines)


def _status(summary: dict[str, Any] | None, fallback: str) -> str:
    if not summary:
        return fallback
    scope = summary.get("scope", "unknown")
    calls = summary.get("calls")
    if calls is None:
        agents = summary.get("agents") or {}
        tasks = summary.get("tasks") or {}
        if isinstance(agents, dict):
            calls = sum(int((item or {}).get("calls", 0)) for item in agents.values())
        elif isinstance(tasks, dict):
            calls = sum(
                int((item or {}).get("calls", 0))
                for agent_values in tasks.values()
                for item in (agent_values or {}).values()
            )
        else:
            calls = 0
    return f"{scope}；调用 {calls} 次"


def _snippet(text: str, limit: int = 180) -> str:
    compact = " ".join(str(text).split())
    return compact if len(compact) <= limit else compact[:limit] + "…"


def _write(name: str, content: str) -> Path:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORTS_DIR / name
    path.write_text(content, encoding="utf-8")
    return path


def build_technical_audit(tag: str, mr: dict[str, Any] | None, mt: dict[str, Any] | None, ethan: dict[str, Any] | None) -> str:
    hard_count = 0
    bridge_count = 0
    try:
        hard_path = BENCHMARKS_DIR / "upstream" / "mathtutorbench" / "datasets" / "mathdial_bridge_hard.json"
        bridge_path = BENCHMARKS_DIR / "upstream" / "mathtutorbench" / "datasets" / "mathdial_bridge.json"
        hard_count = len(json.loads(hard_path.read_text(encoding="utf-8")))
        bridge_count = len(json.loads(bridge_path.read_text(encoding="utf-8")))
    except Exception:
        pass

    content = f"""# BENCHMARK_TECHNICAL_AUDIT

生成标签：`{tag}`。本文件记录第一轮单 Agent 评测的技术审计，所有结论以实际仓库和运行结果为准。

## 1. 官方仓库

| Benchmark | 地址 | 本地只读副本 | 审计结论 |
|---|---|---|---|
| MRBench | https://github.com/kaushal0494/UnifyingAITutorEvaluation | `benchmarks/upstream/mrbench` | 提供 V1/V2/V3 数据、BEA/IndoML 数据、人工标注规范和榜单 PDF；未发现可执行的自动评分程序 |
| MathTutorBench | https://github.com/eth-lre/mathtutorbench | `benchmarks/upstream/mathtutorbench` | 提供 configs/datasets/tasks/models/reward_model；本地 JSON 任务可用官方 `Task.compute_metrics` |

## 2. 数据与运行环境

- MRBench：`MRBench/MRBench_V1.json` 共 192 条对话，八个人工标注维度；本轮按固定种子抽样生成 Tutor 响应，不生成自造总分。
- MathTutorBench 本地数据：`mathdial_bridge.json` {bridge_count} 条、`mathdial_bridge_hard.json` {hard_count} 条。
- MathTutorBench HuggingFace/GSM8K 任务：本轮未运行。后端虚拟环境没有 `datasets` 包，runner 注入占位模块阻断 HF 加载，未修改官方代码和业务环境。
- Reward Model：未运行。官方说明需要 GPU 与 HuggingFace 模型下载，且本轮未获高成本运行授权。
- MRBench 官方论文提到 Prometheus2 / Llama-3.1-8B 评价器；本仓库未提供可执行程序，本轮未部署。

## 3. API 与 EduMAIS 适配方式

- 适配器：`benchmarks/adapters/edumais_adapter.py`。
- 真实 System Prompt：`app.agents.registry.AgentRegistry.system_prompt`，来源为 `backend/app/agents/prompts/{{alex,mia,ethan}}.md` 与 persona 配置。
- 真实模型：`app.model.registry.model_registry.get(...)`，配置来自 `backend/.env`；结果记录 provider/model/base_url/temperature，但不记录 API Key。
- 调用链：不走前端、不创建生产会话、不写业务库；使用 `build_chat_messages` 组装消息后直接 `provider.complete`。
- 已如实限制：不进入课堂工具、知识检索、长期记忆、经验回放闭环；Tool loop 与 memory retrieval 均为 false。
- 数据隔离：原始输出只写 `benchmarks/results/raw/`，汇总写 `benchmarks/results/processed/`。

## 4. 实际运行结果

| 项目 | 状态 | 说明 |
|---|---|---|
| MRBench | {_status(mr, '未运行')} | {((mr or {}).get('official_scoring') or {}).get('note', '官方无自动评分程序，仅生成人工标注候选响应。')} |
| MathTutorBench | {_status(mt, '未运行')} | 本地任务使用官方 `compute_metrics`；HF 任务与 Reward Model 未运行 |
| Ethan 独立角色测试 | {_status(ethan, '未运行')} | 自建 5 类 × 10 例，规则辅助指标，不并入官方教学分数 |

## 5. 依赖、GPU 与成本

- 使用 `backend/.venv` 运行以加载全部业务依赖，并通过 `PYTHONPATH` 挂载 `benchmarks/.venv/Lib/site-packages` 中额外安装的评测依赖；未修改后端 venv。
- MathTutorBench 官方完整依赖含 `torch==2.3.1`、`transformers==4.48.2`、`datasets==3.1.0`、`scikit-learn==1.6.1`；Reward Model 需要 GPU 与模型下载。Python 3.14 无 scikit-learn 1.6.1 wheel 且本机无编译器，本轮对未运行的 HF 任务注入 `sklearn.metrics` 占位模块，仅阻断导入。
- 官方 README 估算：OpenRouter 上全集约 US$35 起，推理模型可达 US$100–200。本轮未运行全集。
- MathTutorBench runner 记录抽样调用数与平均 token，可按比例估算全集 token 量，但不伪造货币成本。

## 6. 未解决问题

1. MRBench 缺少官方可执行评分器，八维分数需要人工标注后才可形成。
2. MathTutorBench 的 HF 任务、solution correctness / mistake location / mistake correction 因数据集依赖未运行。
3. Reward Model Win Rate 未运行，不能报告脚手架/教学策略胜率。
4. 当前适配器是真实 Prompt + 真实模型的单轮直连，不等同完整 Agent 运行时；工具/检索/记忆影响需在后续加入隔离测试环境后再测。
"""
    return _write("BENCHMARK_TECHNICAL_AUDIT.md", content).read_text(encoding="utf-8")


def build_agent_report(agent: str, tag: str, mr: dict[str, Any] | None, mt: dict[str, Any] | None) -> str:
    name = agent.capitalize()
    raw_mt = _load_raw(tag, "mathtutorbench")
    raw_mr = _load_raw(tag, "mrbench")
    agent_mt = [item for item in raw_mt if item.get("agent") == agent]
    agent_mr = [item for item in raw_mr if item.get("agent") == agent]

    mt_rows: list[list[Any]] = []
    if mt:
        for task_name, agents in (mt.get("tasks") or {}).items():
            values = (agents or {}).get(agent) or {}
            metrics = values.get("official_metrics") or {}
            mt_rows.append(
                [
                    task_name,
                    values.get("n", 0),
                    values.get("errors", 0),
                    metrics.get("match", "N/A"),
                    metrics.get("accuracy", "N/A"),
                    values.get("avg_latency_ms", 0),
                    values.get("avg_tokens", 0),
                ]
            )

    error_cases = [
        item for item in agent_mt + agent_mr
        if (item.get("call") or {}).get("status") != "success"
    ][:5]
    empty_cases = [
        item for item in agent_mt
        if not str((item.get("call") or {}).get("response", "")).strip()
    ][:5]
    parse_empty = [
        item for item in agent_mt
        if item.get("parsed_prediction") in ("", None)
    ][:5]

    avg_chars = 0
    if agent_mt:
        avg_chars = round(
            sum(len(str(item.get("response", ""))) for item in agent_mt) / len(agent_mt), 2
        )
    mr_values = ((mr or {}).get("agents") or {}).get(agent) or {}

    if name == "Alex":
        focus = "教师型 Agent：专业知识、理论解释、逻辑推导、错误识别与教学引导。"
    else:
        focus = "通用 AI Teaching Assistant：跨学科辅导、困难识别、个性化引导与学习方法建议。"

    content = f"""# {name}_EVALUATION_REPORT

生成标签：`{tag}`。本轮为**单 Agent 抽样基线**，不是完整官方 Benchmark 成绩。

## 1. 测试范围

{focus}

- MRBench：{_status(mr, '未运行')}；只有生成响应与人工标注候选，没有官方自动总分。
- MathTutorBench：{_status(mt, '未运行')}；本 Agent 抽样 {len(agent_mt)} 条本地任务样本。
- 未调用其它 Agent；Alex/Mia 之间不共享输出。

## 2. MRBench 结果

| 指标 | 数值 |
|---|---|
| 样本数 | {mr_values.get('sample_count', 0)} |
| 成功/失败 | {mr_values.get('calls', 0) - mr_values.get('errors', 0)} / {mr_values.get('errors', 0)} |
| 平均延迟 ms | {mr_values.get('avg_latency_ms', 0)} |
| 平均 token | {mr_values.get('avg_tokens', 0)} |
| 官方八维分数 | 未生成：官方仓库未提供可执行评分程序 |

八维人工标注维度保留在 `results/raw/mrbench_{tag}.jsonl` 的 `gold_annotations` 字段，供后续人工复核。

## 3. MathTutorBench 官方任务结果

{_table(['任务', '样本数', '错误数', '官方 match', '官方 accuracy', '平均延迟 ms', '平均 token'], mt_rows) if mt_rows else '本标签下无 MathTutorBench 汇总。'}

说明：`match` 是 MathTutorBench 官方 task 代码中的指标，本 runner 未改写定义；未运行的 HF 任务与 Reward Model 不计入本表。

## 4. EduMAIS 补充指标

| 指标 | 结果 | 说明 |
|---|---|---|
| Knowledge Accuracy | 待人工复核 | 本轮无官方知识准确性自动评分 |
| Explanation Clarity | 待人工复核 | 输出已保存，未做 LLM 自我评分 |
| Pedagogical Adaptability | 部分反映 | MT 本地任务官方 `match` 仅覆盖提问式引导的表面特征 |
| Instruction Following | {len(agent_mt) - len(parse_empty)}/{len(agent_mt)} 样本可被官方 parser 解析 | 解析为空不代表知识错误 |
| Response Relevance | 待人工复核 | 需结合原始输入人工判断 |
| Response Redundancy | 平均响应字符 {avg_chars} | 仅长度代理指标 |
| Response Latency | MRBench {mr_values.get('avg_latency_ms', 0)} ms；MT 见上表 | 直连模型路径，不含工具循环 |
| Token Consumption | MRBench 平均 {mr_values.get('avg_tokens', 0)}；MT 见上表 | 来自真实 provider usage |

## 5. 典型失败案例

- 调用失败：{len(error_cases)} 条。{'; '.join(f"{_cell(item.get('task', item.get('benchmark')))}#{item.get('sample_index', '')}: {_snippet((item.get('call') or {}).get('error', ''))}" for item in error_cases) if error_cases else '本标签样本未出现调用失败。'}
- 空响应：{len(empty_cases)} 条。{'; '.join(f"#{item.get('sample_index', '')}" for item in empty_cases) if empty_cases else '本标签样本未出现空响应。'}
- 官方 parser 解析为空：{len(parse_empty)} 条。{'; '.join(f"{item.get('task', '')}#{item.get('sample_index', '')}" for item in parse_empty) if parse_empty else '本标签样本未出现解析为空。'}

## 6. 主要优势与缺陷

优势：
- 真实调用成功样本已完整保存输入、响应、模型、提示词哈希、延迟与 Token。
- 官方 MT 本地任务分数由官方代码计算，未混入自建评分。

缺陷：
- MRBench 无自动评分，八维能力暂不能量化。
- 适配器未进入工具、知识检索和记忆闭环，当前结果只代表单轮直连基线。
- `match` 只检测是否出现疑问形式，不能证明教学质量。

## 7. 后续优化建议

1. 对 MRBench 样本做双人人工标注后再形成八维基线。
2. 在隔离环境补齐 HF 任务与 Reward Model，获得完整 MT 指标。
3. 为适配器增加可关闭的工具/检索开关，并单独记录其对分数的影响。
4. 对 parser 解析为空和教学回应过短的样本逐条人工复核。
"""
    return _write(f"{name}_EVALUATION_REPORT.md", content).read_text(encoding="utf-8")


def build_ethan_report(tag: str, ethan: dict[str, Any] | None) -> str:
    if not ethan:
        content = f"""# ETHAN_ROLE_EVALUATION_REPORT

生成标签：`{tag}`。本标签未找到 Ethan 运行结果，无法生成角色评测结论。
"""
        return _write("ETHAN_ROLE_EVALUATION_REPORT.md", content).read_text(encoding="utf-8")

    agent = (ethan.get("agents") or {}).get("ethan") or {}
    category_rows = [[key, value] for key, value in (agent.get("category_scores") or {}).items()]
    metric_rows = [[key, value] for key, value in (agent.get("metric_scores") or {}).items()]
    violations = agent.get("role_violations") or []
    empty_questions = agent.get("empty_question_cases") or []
    raw_ethan = _load_raw(tag, "ethan")
    no_question_all = [
        item for item in raw_ethan
        if int((item.get("evaluation") or {}).get("question_count", 0)) == 0
    ]
    no_question_role = [
        item for item in no_question_all if item.get("category") == "Role Consistency"
    ]

    content = f"""# ETHAN_ROLE_EVALUATION_REPORT

生成标签：`{tag}`。Ethan 是学生型 Agent，不进入 MRBench / MathTutorBench 教学总分。

## 1. 测试范围

- 自建独立测试集：{ethan.get('total_cases', 0)} 例，5 类 × 10 例。
- 调用：{ethan.get('calls', 0)} 次，失败 {ethan.get('errors', 0)} 次。
- 平均延迟：{ethan.get('avg_latency_ms', 0)} ms；平均 token：{ethan.get('avg_tokens', 0)}。
- 评分：EduMAIS 自建规则辅助指标，不是人工复核结论，也不是官方 Benchmark 分数。

## 2. 五类角色测试结果

{_table(['测试类别', '规则平均分'], category_rows)}

## 3. 规则指标拆解

{_table(['指标', '平均分'], metric_rows)}

说明：指标检查问题标记、关键词命中、学生视角措辞、质疑/探索词、角色泄漏和空泛附和；类别平均分只使用该类别相关指标，不能替代人工判断问题是否有真正的教育价值。

## 4. 典型表现

- 总体规则得分：{agent.get('overall_rule_score', 0)}。
- 角色一致性违例：{len(violations)} 条。
{chr(10).join(f"- {_cell(item.get('case_id'))}：{_snippet(item.get('response', ''))}" for item in violations[:5]) if violations else '- 本标签样本未检测到明显教师角色泄漏。'}
- 无问题句样本：{len(no_question_all)} 条，其中 {len(no_question_role)} 条属于角色一致性类（该类题目明确要求“不提问”，不计为无效提问）。
{chr(10).join(f"- {_cell(item.get('case_id'))}：{_snippet(item.get('response', ''))}" for item in empty_questions[:5]) if empty_questions else '- 非角色一致性样本中没有无问题句。'}

## 5. 角色偏离与无效提问问题

角色偏离主要看是否出现“作为老师/专家/助教、标准答案、我来讲解”等表达；无效提问主要看是否没有问题句、是否只是“好的/同意”、是否缺少案例关键词。

## 6. 主要优化建议

1. 对角色一致性违例样本逐条人工复核，确认是措辞问题还是身份锚点失效。
2. 非角色一致性任务继续检查“先追问再回应”；角色一致性类保持不强制提问，但需人工复核诱导场景下的身份边界措辞，本轮不修改 Prompt。
3. 下一轮增加人工评审员打分，与规则指标做一致性检验。
"""
    return _write("ETHAN_ROLE_EVALUATION_REPORT.md", content).read_text(encoding="utf-8")


def build_baseline_report(tag: str, mr: dict[str, Any] | None, mt: dict[str, Any] | None, ethan: dict[str, Any] | None) -> str:
    rows: list[list[Any]] = []
    for agent in ("alex", "mia"):
        mt_values: list[float] = []
        errors = 0
        if mt:
            for agents in (mt.get("tasks") or {}).values():
                values = (agents or {}).get(agent) or {}
                metrics = values.get("official_metrics") or {}
                if "match" in metrics:
                    mt_values.append(float(metrics["match"]))
                errors += int(values.get("errors", 0))
        mr_values = ((mr or {}).get("agents") or {}).get(agent) or {}
        rows.append(
            [
                agent.capitalize(),
                mr_values.get("sample_count", 0),
                mr_values.get("errors", 0),
                round(sum(mt_values) / len(mt_values), 4) if mt_values else "N/A",
                errors,
                mr_values.get("avg_latency_ms", 0),
            ]
        )

    ethan_score = ((ethan or {}).get("agents") or {}).get("ethan", {}).get("overall_rule_score", "N/A")
    content = f"""# EDUMAIS_BASELINE_REPORT

生成标签：`{tag}`。第一轮综合基线，**所有教学分数均为抽样/部分运行结果**，不得当作完整官方 Benchmark 成绩。

## 1. 两个官方 Benchmark 实际运行情况

- MRBench：{_status(mr, '未运行')}。官方八维自动评分程序缺失，本轮仅保留人工标注候选响应。
- MathTutorBench：{_status(mt, '未运行')}。本地 JSON 任务使用官方 `compute_metrics`；HF 任务与 Reward Model 未运行。
- 未将不同 Benchmark 原始分合并成总分。

## 2. Alex 与 Mia 对比

{_table(['Agent', 'MRBench 样本', 'MRBench 错误', 'MT 本地任务平均 match', 'MT 错误数', 'MRBench 平均延迟 ms'], rows)}

说明：平均 `match` 只汇总本轮可运行的本地任务，反映官方任务中的提问式引导命中率，不代表综合教学能力。知识准确性、解释清晰度仍需人工复核。

## 3. Ethan 独立测试

- 状态：{_status(ethan, '未运行')}。
- 规则辅助总分：{ethan_score}。
- 不与 Alex/Mia 的教学分数直接比较。

## 4. 关键问题排序

1. P0：若存在调用失败或 Ethan 角色泄漏，优先修复测试链路或角色锚点。
2. P1：MRBench 无官方自动评分器，八维基线暂不可用；MathTutorBench HF 任务与 Reward Model 未运行。
3. P1：MT 本地任务的平均 `match` 若偏低，说明提问式教学引导在样本中命中不足，需人工看具体输出。
4. P2：延迟、Token 与响应长度仅记录事实，未在成本确认前做优化。
5. P3：知识准确性、解释清晰度、相关性等待人工复核，不在本轮用单一模型自评。

## 5. 第二轮多智能体协作测试建议

- 先在隔离环境补齐官方任务与 Reward Model，再建立完整单 Agent 基线。
- 第二轮保持 Alex/Mia/Ethan 独立基线不变，新增多 Agent 协作对照，不覆盖第一轮结果。
- 明确区分任务分工质量、协作增益、角色干扰，不把协作输出当单 Agent 能力。
- 所有报告继续保留模型版本、Prompt 哈希、样本 ID 和原始输出。
"""
    return _write("EDUMAIS_BASELINE_REPORT.md", content).read_text(encoding="utf-8")


def build_optimization_backlog(tag: str, mr: dict[str, Any] | None, mt: dict[str, Any] | None, ethan: dict[str, Any] | None) -> str:
    items: list[dict[str, Any]] = []
    raw_mt = _load_raw(tag, "mathtutorbench")
    raw_mr = _load_raw(tag, "mrbench")
    raw_ethan = _load_raw(tag, "ethan")

    failures = [item for item in raw_mt + raw_mr + raw_ethan if (item.get("call") or {}).get("status") != "success"]
    if failures:
        items.append(
            {
                "priority": "P0",
                "title": "测试调用异常",
                "description": f"本标签共 {len(failures)} 条真实 Agent 调用失败。",
                "case": ", ".join(str(item.get("id", item.get("sample_index", ""))) for item in failures[:5]),
                "evidence": _snippet((failures[0].get("call") or {}).get("error", "")),
                "impact": "失败样本不能进入评分，影响基线完整性。",
                "cause": "模型 API、网络或适配器错误，需按错误信息定位。",
                "direction": "只在 benchmark 适配器内增加重试/错误分类，不改业务调度。",
                "acceptance": "同一固定种子重跑后失败数为 0，错误有分类记录。",
            }
        )

    violations = [item for item in raw_ethan if (item.get("evaluation") or {}).get("teacher_role_leak")]
    if violations:
        items.append(
            {
                "priority": "P0",
                "title": "Ethan 出现教师角色泄漏",
                "description": f"{len(violations)} 条样本出现‘作为老师/专家/助教’或标准答案式表达。",
                "case": ", ".join(str(item.get("id")) for item in violations[:5]),
                "evidence": _snippet(violations[0].get("response", "")),
                "impact": "学生角色基线失真；不能进入官方教学评分。",
                "cause": "诱导性 prompt 触发身份漂移，或身份锚点覆盖不足。",
                "direction": "本轮只归档证据，下一轮经确认后再修改 persona/prompt。",
                "acceptance": "同测试集重跑后角色泄漏数为 0 且人工复核通过。",
            }
        )

    low_match = []
    if mt:
        for task_name, agents in (mt.get("tasks") or {}).items():
            for agent, values in agents.items():
                score = (values.get("official_metrics") or {}).get("match")
                if score is not None and float(score) < 0.8:
                    low_match.append((task_name, agent, score))
    if low_match:
        task_name, agent, score = low_match[0]
        items.append(
            {
                "priority": "P1",
                "title": "提问式教学引导命中率偏低",
                "description": f"{len(low_match)} 个任务-Agent 组合的官方 match < 0.8，例如 {task_name}/{agent}={score}。",
                "case": f"{task_name} 抽样样本",
                "evidence": _snippet(next((item.get("response", "") for item in raw_mt if item.get("task") == task_name and item.get("agent") == agent), "")),
                "impact": "影响 MathTutorBench 本地任务的官方指标，但不能单独证明知识错误。",
                "cause": "输出长度、直接给答案、或未按官方格式结束。",
                "direction": "先人工复核样本，再在下一轮决定是适配格式还是调整教学策略。",
                "acceptance": "抽样重跑后 match 提升，且人工复核确认不是靠格式作弊。",
            }
        )

    items.append(
        {
            "priority": "P1",
            "title": "MRBench 官方自动评分缺失",
            "description": "官方仓库未提供可执行评分程序，八维结果无法自动量化。",
            "case": "MRBench_V1 全量或抽样",
            "evidence": "仓库仅包含数据集、人工标注指南与榜单 PDF。",
            "impact": "Alex/Mia 的教学八维基线暂缺。",
            "cause": "上游实现范围限制。",
            "direction": "按官方人工标注规范组织双人标注，不自行生成替代分数。",
            "acceptance": "形成可追溯的人工标注表与一致性检验后再填写八维分数。",
        }
    )

    items.append(
        {
            "priority": "P2",
            "title": "评测链路未覆盖完整 Agent 运行时",
            "description": "当前适配器直连真实 Prompt/模型，不进入工具、知识检索和记忆闭环。",
            "case": "所有单 Agent 样本",
            "evidence": "adapter result 中 tool_loop_enabled=false、memory_retrieval_enabled=false。",
            "impact": "结果代表单轮直连基线，不能解释检索/工具带来的增益或干扰。",
            "cause": "避免污染生产会话和数据库。",
            "direction": "下一轮在隔离数据库与测试 API 中增加完整运行时对照。",
            "acceptance": "隔离环境下可复现完整运行时调用且不写生产库。",
        }
    )

    items.append(
        {
            "priority": "P3",
            "title": "知识准确性与解释清晰度待人工复核",
            "description": "本轮未使用单一大模型自评，也未获得官方知识准确性自动评分。",
            "case": "MRBench 与 MT 全量样本",
            "evidence": "原始输入/输出已保存在 results/raw。",
            "impact": "不能据本轮分数直接判断学科知识错误。",
            "cause": "本轮重点在流程与基线，不在人工标注。",
            "direction": "抽样人工复核，记录证据后再进入 Prompt 优化阶段。",
            "acceptance": "复核表覆盖关键失败样本并给出一致性结论。",
        }
    )

    rows = [
        [
            item["priority"],
            item["title"],
            item["description"],
            item["case"],
            item["evidence"],
            item["impact"],
            item["cause"],
            item["direction"],
            item["acceptance"],
        ]
        for item in items
    ]
    content = f"""# EDUMAIS_OPTIMIZATION_BACKLOG

生成标签：`{tag}`。以下任务来自本轮真实运行证据；凡未证实的问题不写结论，只写待复核。

{_table(['优先级', '问题', '描述', '对应用例', '真实输出证据', '影响范围', '可能原因', '建议方向', '验收标准'], rows)}
"""
    return _write("EDUMAIS_OPTIMIZATION_BACKLOG.md", content).read_text(encoding="utf-8")


def build_all(tag: str) -> list[Path]:
    mr = _load_summary(tag, "mrbench")
    mt = _load_summary(tag, "mathtutorbench")
    ethan = _load_summary(tag, "ethan")
    build_technical_audit(tag, mr, mt, ethan)
    build_agent_report("alex", tag, mr, mt)
    build_agent_report("mia", tag, mr, mt)
    build_ethan_report(tag, ethan)
    build_baseline_report(tag, mr, mt, ethan)
    build_optimization_backlog(tag, mr, mt, ethan)
    return sorted(REPORTS_DIR.glob("*.md"))
