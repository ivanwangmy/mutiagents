from __future__ import annotations

import json
import random
import sys
import types
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from adapters.edumais_adapter import EduMAISAdapter

BENCHMARKS_DIR = Path(__file__).resolve().parents[1]
CONFIG_PATH = BENCHMARKS_DIR / "configs" / "benchmark_config.yaml"


def _install_offline_guards() -> None:
    """阻断本轮不运行任务所需的外部依赖；本地 JSON 任务仍走官方 task 代码。"""
    if "datasets" not in sys.modules:
        module = types.ModuleType("datasets")

        def _blocked(*_args: Any, **_kwargs: Any) -> Any:
            raise RuntimeError(
                "HuggingFace dataset loading is disabled in the offline benchmark adapter."
            )

        module.load_dataset = _blocked
        module.Dataset = type("Dataset", (), {})
        sys.modules["datasets"] = module

    if "sklearn" not in sys.modules:
        sklearn = types.ModuleType("sklearn")
        metrics = types.ModuleType("sklearn.metrics")

        def _blocked_metric(*_args: Any, **_kwargs: Any) -> Any:
            raise RuntimeError(
                "sklearn metrics are unavailable; HF-based tasks are not run in this phase."
            )

        for name in ("f1_score", "accuracy_score", "precision_score", "recall_score"):
            setattr(metrics, name, _blocked_metric)
        sklearn.metrics = metrics
        sys.modules["sklearn"] = sklearn
        sys.modules["sklearn.metrics"] = metrics


def _sample_indices(total: int, limit: int, seed: int) -> list[int]:
    if limit <= 0 or limit >= total:
        return list(range(total))
    return sorted(random.Random(seed).sample(range(total), limit))


def run_mathtutorbench(
    agents: list[str],
    *,
    limit: int,
    seed: int,
    tag: str,
) -> dict[str, Any]:
    config = _load_config()
    upstream = BENCHMARKS_DIR / config["upstream"]["mathtutorbench"]

    _install_offline_guards()
    sys.path.insert(0, str(upstream))

    import tasks  # noqa: F401  注册官方任务
    from registry import TaskRegistry  # noqa: E402
    from tasks.base import TaskConfig  # noqa: E402

    adapter = EduMAISAdapter()
    local_configs = config["mathtutorbench"]["local_configs"]
    raw: list[dict[str, Any]] = []
    task_summaries: dict[str, dict[str, Any]] = {}
    dataset_totals: dict[str, int] = {}

    for config_name in local_configs:
        config_data = yaml.safe_load((upstream / "configs" / config_name).read_text(encoding="utf-8"))
        task_config = TaskConfig(**config_data)
        if task_config.dataset_path.startswith("datasets/"):
            task_config.dataset_path = str(upstream / task_config.dataset_path)
        task_cls = TaskRegistry.get_task(task_config.name)
        task = task_cls(task_config)
        examples = task.get_test_examples()
        dataset_totals[task_config.name] = len(examples)
        indices = _sample_indices(len(examples), limit, seed)
        task_summaries[task_config.name] = {}

        for agent in agents:
            predictions: list[Any] = []
            targets: list[Any] = []
            call_count = 0
            error_count = 0
            latency_sum = 0.0
            token_sum = 0.0

            for sample_no, index in enumerate(indices):
                example = dict(examples[index])
                example["shots"] = task_config.few_shot_samples or ""
                official_prompt = task.get_system_prompt(example)
                target = task.format_ground_truth(example)
                prompt = (
                    "你正在参加 MathTutorBench 官方任务评测。请严格按下面的任务指令输出，"
                    "不要添加与任务无关的开头或解释。\n\n"
                    f"{official_prompt}"
                )
                result = adapter.run_agent(agent, prompt, stop=task_config.stop)
                response = result.get("response", "")
                prediction = task.parse_response(response)
                predictions.append(prediction)
                targets.append(target)
                call_count += 1
                error_count += int(result["status"] != "success")
                latency_sum += float(result.get("latency_ms", 0))
                token_sum += float((result.get("token_usage") or {}).get("total_tokens", 0))
                raw.append(
                    {
                        "benchmark": "MathTutorBench",
                        "task": task_config.name,
                        "config": config_name,
                        "agent": agent,
                        "sample_index": index,
                        "sample_no": sample_no,
                        "dataset_path": task_config.dataset_path,
                        "input": example,
                        "official_task_prompt": official_prompt,
                        "adapter_prompt": prompt,
                        "response": response,
                        "parsed_prediction": prediction,
                        "ground_truth": target,
                        "call": result,
                    }
                )

            # 官方评分：直接调用官方 Task.compute_metrics，不重写指标定义。
            official_metrics = task.compute_metrics(predictions, targets)
            task_summaries[task_config.name][agent] = {
                "n": len(predictions),
                "calls": call_count,
                "errors": error_count,
                "official_metrics": official_metrics,
                "avg_latency_ms": round(latency_sum / call_count, 2) if call_count else 0,
                "total_tokens": int(token_sum),
                "avg_tokens": round(token_sum / call_count, 2) if call_count else 0,
            }

    raw_path = BENCHMARKS_DIR / "results" / "raw" / f"mathtutorbench_{tag}.jsonl"
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    with raw_path.open("w", encoding="utf-8") as handle:
        for item in raw:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")

    full_calls = sum(dataset_totals.values()) * len(agents)
    sampled_calls = len(raw)
    avg_tokens = (
        sum(float((item.get("call") or {}).get("token_usage", {}).get("total_tokens", 0)) for item in raw)
        / sampled_calls
        if sampled_calls
        else 0
    )
    summary = {
        "benchmark": "MathTutorBench",
        "scope": "sampled_local_tasks",
        "seed": seed,
        "sample_limit_per_task": limit,
        "dataset_totals": dataset_totals,
        "agents": agents,
        "tasks": task_summaries,
        "full_run_estimate": {
            "full_local_calls": full_calls,
            "sampled_calls": sampled_calls,
            "sampled_ratio": round(sampled_calls / full_calls, 4) if full_calls else 0,
            "avg_tokens_per_call": round(avg_tokens, 2),
            "estimated_full_tokens": int(avg_tokens * full_calls),
            "currency_cost": "未估算：需确认具体模型单价且须获得高成本运行授权",
        },
        "not_run": {
            "huggingface_tasks": config["mathtutorbench"]["unavailable_configs"],
            "reward_model": config["mathtutorbench"]["reward_model"],
            "reason": "本轮缺少 datasets 依赖/GPU 与模型下载授权，且未获完整运行成本确认。",
        },
        "scoring_owner": "MathTutorBench official Task.compute_metrics",
        "raw_file": str(raw_path.relative_to(BENCHMARKS_DIR)),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    processed_path = BENCHMARKS_DIR / "results" / "processed" / f"mathtutorbench_{tag}.json"
    processed_path.parent.mkdir(parents=True, exist_ok=True)
    processed_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return summary


def _load_config() -> dict[str, Any]:
    return yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
