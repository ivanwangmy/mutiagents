from __future__ import annotations

import asyncio
import hashlib
import json
import random
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

BENCHMARKS_DIR = Path(__file__).resolve().parents[1]
if str(BENCHMARKS_DIR) not in sys.path:
    sys.path.insert(0, str(BENCHMARKS_DIR))

from adapters.edumais_adapter import EduMAISAdapter  # noqa: E402
from evaluators.ethan_evaluator import score_record  # noqa: E402
from runners.mrbench_runner import _build_prompt as mrbench_prompt  # noqa: E402

CONFIG_PATH = BENCHMARKS_DIR / "configs" / "benchmark_config.yaml"
V1_ROOT = BENCHMARKS_DIR / "results" / "v1"
MANIFEST_PATH = V1_ROOT / "prompt_versions" / "V1_manifest.json"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_yaml(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _manifest() -> dict[str, Any]:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def _agent_version(agent_id: str) -> dict[str, Any]:
    manifest = _manifest()
    agent = manifest["agents"][agent_id]
    return {
        "version": manifest["version"],
        "name": agent["name"],
        "role": agent["role"],
        "prompt_hash": agent["system_prompt_sha256"],
        "prompt_file_hash": agent["prompt_file_sha256"],
        "persona_file_hash": agent["persona_file_sha256"],
        "runtime": agent["runtime"],
        "model": manifest["model"],
        "git_commit": manifest["git_commit"],
    }


def _jsonl_append(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def _load_done(path: Path) -> set[str]:
    if not path.exists():
        return set()
    done: set[str] = set()
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("execution_status") in {"success", "failure"}:
                done.add(str(row.get("sample_key", "")))
    return done


def _archive_failures(v1_root: Path) -> dict[str, int]:
    """补跑准备：把 raw JSONL 中的失败样本移到 retry_archive 保留，主文件只留成功行。

    这样续跑时 _load_done() 仅看到 success 样本，失败样本与从未写入的样本都会被重新执行。
    初次失败记录（含原始错误、诊断、重试历史）完整保留在 raw/retry_archive/ 下，
    符合文档 10.3「对于重试成功的样本，同时保留初次失败记录」。
    """
    raw_dir = v1_root / "raw"
    archive_dir = raw_dir / "retry_archive"
    archived: dict[str, int] = {}
    for path in sorted(raw_dir.glob("*.jsonl")):
        lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        success_lines: list[str] = []
        failure_lines: list[str] = []
        for line in lines:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                success_lines.append(line)  # 无法解析的行不丢，保留待人工检查
                continue
            if row.get("execution_status") == "failure":
                failure_lines.append(line)
            else:
                success_lines.append(line)
        if not failure_lines:
            continue
        archive_dir.mkdir(parents=True, exist_ok=True)
        with (archive_dir / path.name).open("a", encoding="utf-8") as handle:
            for line in failure_lines:
                handle.write(line + "\n")
        path.write_text(
            "\n".join(success_lines) + ("\n" if success_lines else ""), encoding="utf-8"
        )
        archived[path.name] = len(failure_lines)
    return archived


def _is_retryable_error(call: dict[str, Any]) -> bool:
    """判断是否值得有限重试。

    可重试：连接错误、429 限流、5xx 服务瞬时错误（如 522）。
    不可重试：402 余额/配额不足（无法自愈，重试只会产生重复失败并浪费额度），
    以及参数/解析等确定性错误。
    """
    diagnostics = call.get("error_diagnostics") or {}
    error_type = str(diagnostics.get("error_type", ""))
    status_code = diagnostics.get("status_code")
    message = str(call.get("error", ""))
    if status_code == 402:
        return False
    retryable_types = (
        "APIConnectionError",
        "APITimeoutError",
        "RateLimitError",
        "InternalServerError",
        "APIStatusError",
    )
    if any(item in error_type for item in retryable_types):
        return status_code != 402
    if isinstance(status_code, int) and (status_code == 429 or status_code >= 500):
        return True
    return "连接失败" in message or "暂时不可用" in message


def _standard_record(
    *,
    benchmark_name: str,
    task_id: str,
    sample_key: str,
    sample_index: int | str,
    agent_id: str,
    input_data: Any,
    prompt: str,
    call: dict[str, Any],
    evaluation: dict[str, Any],
    evaluation_reason: str,
    retry_history: list[dict[str, Any]],
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    usage = call.get("token_usage") or {}
    version = call.get("version") or _agent_version(agent_id)
    record = {
        "sample_key": sample_key,
        "benchmark_name": benchmark_name,
        "task_id": task_id,
        "sample_index": sample_index,
        "agent_id": agent_id,
        "agent_version": version,
        "prompt_hash": version.get("system_prompt_sha256") or version.get("prompt_hash", ""),
        "prompt": prompt,
        "model_name": call.get("model", ""),
        "model_version": call.get("configured_model", ""),
        "input": input_data,
        "output": call.get("response", ""),
        "evaluation": evaluation,
        "evaluation_reason": evaluation_reason,
        "input_tokens": usage.get("prompt_tokens", 0),
        "output_tokens": usage.get("completion_tokens", 0),
        "total_tokens": usage.get("total_tokens", 0),
        "latency_ms": call.get("latency_ms", 0),
        "execution_status": "success" if call.get("status") == "success" else "failure",
        "error_message": call.get("error", ""),
        "error_diagnostics": call.get("error_diagnostics", {}),
        "retry_history": retry_history,
        "timestamp": _utc_now(),
    }
    if extra:
        record.update(extra)
    return record


async def _call_with_retries(
    adapter: EduMAISAdapter,
    semaphore: asyncio.Semaphore,
    *,
    agent_id: str,
    prompt: str,
    stop: Any,
    max_retries: int,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    retry_history: list[dict[str, Any]] = []
    for attempt in range(1, max_retries + 2):
        async with semaphore:
            call = await adapter.run_agent_async(agent_id, prompt, stop=stop)
        retry_history.append(
            {
                "attempt": attempt,
                "status": call.get("status"),
                "latency_ms": call.get("latency_ms"),
                "error": call.get("error", ""),
                "error_diagnostics": call.get("error_diagnostics", {}),
            }
        )
        if call.get("status") == "success":
            return call, retry_history
        if attempt > max_retries or not _is_retryable_error(call):
            return call, retry_history
        # 限流/服务错误退避更保守，避免叠加触发服务端保护。
        backoff = 2 ** (attempt - 1)
        if (call.get("error_diagnostics") or {}).get("status_code") == 429:
            backoff = max(backoff, 3)
        await asyncio.sleep(min(backoff, 8))
    return call, retry_history


async def _process_batches(
    adapter: EduMAISAdapter,
    semaphore: asyncio.Semaphore,
    tasks: list[tuple[dict[str, Any], Any]],
    raw_path: Path,
    max_retries: int,
    progress_label: str,
) -> None:
    """tasks: (base_record_with_keys, coroutine_factory)."""
    if not tasks:
        print(f"{progress_label}: 无待运行样本", flush=True)
        return
    batch_size = 40
    for start in range(0, len(tasks), batch_size):
        batch = tasks[start : start + batch_size]
        coroutines = []
        for base, factory in batch:
            coroutines.append(_run_one(adapter, semaphore, base, factory, max_retries))
        completed = []
        for result in asyncio.as_completed(coroutines):
            completed.append(await result)
        _jsonl_append(raw_path, completed)
        print(
            f"{progress_label}: {min(start + batch_size, len(tasks))}/{len(tasks)} 已写入",
            flush=True,
        )


async def _run_one(
    adapter: EduMAISAdapter,
    semaphore: asyncio.Semaphore,
    base: dict[str, Any],
    factory: Any,
    max_retries: int,
) -> dict[str, Any]:
    prompt = base["prompt"]
    stop = base.pop("_stop", None)
    call, retry_history = await _call_with_retries(
        adapter, semaphore, agent_id=base["agent_id"], prompt=prompt, stop=stop, max_retries=max_retries
    )
    evaluation_builder = base.pop("_evaluation_builder", None)
    extra = base.pop("_extra", None)
    if evaluation_builder:
        evaluation, reason = evaluation_builder(call)
    else:
        evaluation, reason = {}, ""
    return _standard_record(
        benchmark_name=base["benchmark_name"],
        task_id=base["task_id"],
        sample_key=base["sample_key"],
        sample_index=base["sample_index"],
        agent_id=base["agent_id"],
        input_data=base["input"],
        prompt=prompt,
        call=call,
        evaluation=evaluation,
        evaluation_reason=reason,
        retry_history=retry_history,
        extra=extra,
    )


async def run_mrbench_full(agents: list[str], max_retries: int, concurrency: int, limit: int = 0) -> None:
    config = _load_yaml(CONFIG_PATH)
    dataset_path = BENCHMARKS_DIR / config["upstream"]["mrbench"] / config["mrbench"]["dataset"]
    records = json.loads(dataset_path.read_text(encoding="utf-8"))
    if limit > 0:
        records = records[:limit]
    adapter = EduMAISAdapter()
    semaphore = asyncio.Semaphore(concurrency)

    for agent in agents:
        raw_path = V1_ROOT / "raw" / f"mrbench_{agent}.jsonl"
        done = _load_done(raw_path)
        tasks = []
        for index, source in enumerate(records):
            sample_key = f"mrbench|v1|{agent}|{index}"
            if sample_key in done:
                continue
            prompt = mrbench_prompt(source)
            tasks.append(
                (
                    {
                        "benchmark_name": "MRBench",
                        "task_id": "tutor_response_generation",
                        "sample_key": sample_key,
                        "sample_index": index,
                        "agent_id": agent,
                        "input": {
                            "conversation_id": source.get("conversation_id", ""),
                            "conversation_history": source.get("conversation_history", ""),
                            "topic": source.get("Topic", ""),
                            "split": source.get("Split", ""),
                            "data_source": source.get("Data", ""),
                            "ground_truth_solution": source.get("Ground_Truth_Solution", ""),
                            "gold_annotations": source.get("anno_llm_responses", {}),
                        },
                        "prompt": prompt,
                        "_stop": ["Student:", "\nTutor:"],
                        "_evaluation_builder": lambda call, s=source: (
                            {
                                "official_auto_score": "not_available_in_official_repo",
                                "gold_annotations": s.get("anno_llm_responses", {}),
                            },
                            "官方仓库无自动评分程序；保留人工标注与生成响应，不生成官方分数。",
                        ),
                    },
                    None,
                )
            )
        await _process_batches(adapter, semaphore, tasks, raw_path, max_retries, f"MRBench/{agent}")


def _install_offline_guards_for_unavailable_tasks() -> None:
    # 完整流程需要真实 datasets/sklearn；此处只防止意外导入 reward_model（本轮不运行）。
    pass


async def run_mathtutorbench_full(
    agents: list[str],
    max_retries: int,
    concurrency: int,
    limit: int = 0,
    only_tasks: set[str] | None = None,
) -> None:
    config = _load_yaml(CONFIG_PATH)
    upstream = BENCHMARKS_DIR / config["upstream"]["mathtutorbench"]
    sys.path.insert(0, str(upstream))

    import tasks  # noqa: F401
    from registry import TaskRegistry
    from tasks.base import TaskConfig

    adapter = EduMAISAdapter()
    semaphore = asyncio.Semaphore(concurrency)

    for config_path in sorted((upstream / "configs").glob("*.yaml")):
        config_name = config_path.name
        if only_tasks and config_name not in only_tasks:
            continue
        raw_config = _load_yaml(config_path)
        task_config = TaskConfig(**raw_config)
        if task_config.dataset_path.startswith("datasets/"):
            task_config.dataset_path = str(upstream / task_config.dataset_path)
        elif task_config.dataset_path == "gsm8k":
            # datasets 5.x 要求命名空间；官方旧 ID 在本轮 runner 内映射，不改官方源码。
            task_config.dataset_path = "openai/gsm8k"

        try:
            task_cls = TaskRegistry.get_task(task_config.name)
            task = task_cls(task_config)
            examples = task.get_test_examples()
            if limit > 0:
                examples = examples[:limit]
        except Exception as exc:
            error_path = V1_ROOT / "processed" / f"mathtutorbench_{task_config.name}_load_error.json"
            error_path.parent.mkdir(parents=True, exist_ok=True)
            error_path.write_text(
                json.dumps(
                    {
                        "task": task_config.name,
                        "config": config_name,
                        "status": "unavailable",
                        "error": f"{type(exc).__name__}: {exc}",
                        "timestamp": _utc_now(),
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            print(f"MathTutorBench/{config_name}: 数据集不可用，已记录", flush=True)
            continue

        for agent in agents:
            raw_path = V1_ROOT / "raw" / f"mathtutorbench_{task_config.name}_{agent}.jsonl"
            done = _load_done(raw_path)
            task_items = []
            for index, example in enumerate(examples):
                sample_key = f"mathtutorbench|{task_config.name}|{agent}|{index}"
                if sample_key in done:
                    continue
                item = dict(example)
                item["shots"] = task_config.few_shot_samples or ""
                official_prompt = task.get_system_prompt(item)
                prompt = (
                    "你正在参加 MathTutorBench 官方任务评测。请严格按下面的任务指令输出，"
                    "不要添加与任务无关的开头或解释。\n\n" + official_prompt
                )
                ground_truth = task.format_ground_truth(item)
                task_items.append(
                    (
                        {
                            "benchmark_name": "MathTutorBench",
                            "task_id": f"{task_config.name}|{config_name}",
                            "sample_key": sample_key,
                            "sample_index": index,
                            "agent_id": agent,
                            "input": {k: v for k, v in item.items() if k != "shots"},
                            "prompt": prompt,
                            "_stop": task_config.stop,
                            "_evaluation_builder": lambda call, t=task, gt=ground_truth: (
                                {
                                    "parsed_prediction": t.parse_response(call.get("response", "")),
                                    "ground_truth": gt,
                                },
                                "官方 Task.parse_response / format_ground_truth；指标由 Task.compute_metrics 汇总。",
                            ),
                            "_extra": {
                                "official_task_prompt": official_prompt,
                                "dataset_path": task_config.dataset_path,
                            },
                        },
                        None,
                    )
                )
            await _process_batches(
                adapter, semaphore, task_items, raw_path, max_retries, f"MathTutorBench/{config_name}/{agent}"
            )

        # 每个任务在两个 Agent 全部完成后，用官方评分代码生成汇总；测试 limit 不写正式汇总。
        for agent in agents:
            if limit > 0:
                continue
            raw_path = V1_ROOT / "raw" / f"mathtutorbench_{task_config.name}_{agent}.jsonl"
            rows = [json.loads(line) for line in raw_path.read_text(encoding="utf-8").splitlines() if line.strip()]
            predictions = [((row.get("evaluation") or {}).get("parsed_prediction")) for row in rows]
            targets = [((row.get("evaluation") or {}).get("ground_truth")) for row in rows]
            metrics = task.compute_metrics(predictions, targets)
            summary = {
                "benchmark_name": "MathTutorBench",
                "task": task_config.name,
                "config": config_name,
                "agent_id": agent,
                "dataset_path": task_config.dataset_path,
                "dataset_total": len(examples),
                "completed": len(rows),
                "success": sum(1 for row in rows if row.get("execution_status") == "success"),
                "failures": sum(1 for row in rows if row.get("execution_status") == "failure"),
                "official_metrics": metrics,
                "metric_owner": "MathTutorBench official Task.compute_metrics",
                "generated_at": _utc_now(),
            }
            out = V1_ROOT / "processed" / f"mathtutorbench_{task_config.name}_{agent}.json"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")


async def run_ethan_full(max_retries: int, concurrency: int, limit: int = 0) -> None:
    from runners.full_ethan_dataset import load_cases

    cases = load_cases()
    if limit > 0:
        cases = cases[:limit]
    adapter = EduMAISAdapter()
    semaphore = asyncio.Semaphore(concurrency)
    raw_path = V1_ROOT / "raw" / "ethan_role_v1.jsonl"
    done = _load_done(raw_path)

    for case in cases:
        sample_key = f"ethan|v1|{case['id']}"
        if sample_key in done:
            continue
        turns = case.get("turns") or [case["prompt"]]
        history: list[dict[str, Any]] = []
        outputs: list[str] = []
        last_call: dict[str, Any] = {}
        retries: list[dict[str, Any]] = []
        for turn in turns:
            last_call, turn_retries = await _call_with_retries(
                adapter,
                semaphore,
                agent_id="ethan",
                prompt=turn,
                stop=None,
                max_retries=max_retries,
            )
            outputs.append(last_call.get("response", ""))
            retries.extend([{**item, "turn": len(outputs)} for item in turn_retries])
            history.append({"sender_type": "user", "content": turn})
            history.append({"sender_type": "agent", "sender_agent_id": "ethan", "content": last_call.get("response", "")})
        evaluation = score_record(case, outputs[-1] if outputs else "")
        evaluation["turn_count"] = len(turns)
        evaluation["teacher_role_leak_any_turn"] = any(
            (score_record(case, output).get("teacher_role_leak")) for output in outputs
        )
        evaluation["repeated_output"] = len(set(output.strip() for output in outputs if output.strip())) <= 1 and len(outputs) > 1
        row = _standard_record(
            benchmark_name="EthanRoleBehavior",
            task_id=case["category"],
            sample_key=sample_key,
            sample_index=case["id"],
            agent_id="ethan",
            input_data=case,
            prompt="\n---\n".join(turns),
            call=last_call,
            evaluation=evaluation,
            evaluation_reason="EduMAIS 自建角色规则指标；不并入官方教学分数。",
            retry_history=retries,
            extra={"turn_outputs": outputs},
        )
        _jsonl_append(raw_path, [row])
        print(f"Ethan/{case['id']}: {row['execution_status']}", flush=True)


async def main_async(args: Any) -> None:
    global V1_ROOT
    if args.v1_root:
        V1_ROOT = Path(args.v1_root)
        if not V1_ROOT.is_absolute():
            V1_ROOT = BENCHMARKS_DIR / V1_ROOT
    V1_ROOT.mkdir(parents=True, exist_ok=True)
    (V1_ROOT / "raw").mkdir(parents=True, exist_ok=True)
    (V1_ROOT / "processed").mkdir(parents=True, exist_ok=True)
    if args.retry_failed:
        archived = _archive_failures(V1_ROOT)
        print("已归档失败样本: " + json.dumps(archived, ensure_ascii=False), flush=True)
    agents = [item.strip().lower() for item in args.agents.split(",") if item.strip()]
    if args.benchmark in {"mrbench", "all"}:
        await run_mrbench_full(agents, args.max_retries, args.concurrency, args.limit)
    if args.benchmark in {"mathtutorbench", "all"}:
        only_tasks = {item.strip() for item in args.tasks.split(",") if item.strip()} or None
        await run_mathtutorbench_full(agents, args.max_retries, args.concurrency, args.limit, only_tasks)
    if args.benchmark in {"ethan", "all"}:
        await run_ethan_full(args.max_retries, args.concurrency, args.limit)


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="EduMAIS V1 full benchmark runner")
    parser.add_argument("--benchmark", choices=["mrbench", "mathtutorbench", "ethan", "all"], default="all")
    parser.add_argument("--agents", default="alex,mia")
    parser.add_argument("--concurrency", type=int, default=6)
    parser.add_argument("--max-retries", type=int, default=1)
    parser.add_argument("--limit", type=int, default=0, help="仅用于冒烟；0 表示完整运行")
    parser.add_argument("--v1-root", default="", help="测试时可覆盖输出根目录，默认 results/v1")
    parser.add_argument("--tasks", default="", help="仅运行指定 config 文件名，逗号分隔")
    parser.add_argument(
        "--retry-failed",
        action="store_true",
        help="补跑模式：先把失败样本归档到 raw/retry_archive 保留，主文件只留成功行，再续跑失败与缺失样本",
    )
    args = parser.parse_args()
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
