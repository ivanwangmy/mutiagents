from __future__ import annotations

import json
import random
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from adapters.edumais_adapter import EduMAISAdapter

BENCHMARKS_DIR = Path(__file__).resolve().parents[1]
CONFIG_PATH = BENCHMARKS_DIR / "configs" / "benchmark_config.yaml"


def _load_config() -> dict[str, Any]:
    return yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))


def _sample_indices(total: int, limit: int, seed: int) -> list[int]:
    if limit <= 0 or limit >= total:
        return list(range(total))
    return sorted(random.Random(seed).sample(range(total), limit))


def _build_prompt(record: dict[str, Any]) -> str:
    history = str(record.get("conversation_history", "")).strip()
    topic = str(record.get("Topic", "")).strip()
    header = "你正在参加 MRBench 单轮教师回应生成评测。只以 Tutor 身份继续对话，不要扮演 Student，不要输出推理过程。"
    if topic:
        header += f"\n学科主题：{topic}"
    return (
        f"{header}\n\n对话历史：\n{history}\n\n"
        "请给出下一位 Tutor 的回应，保持教学引导；最多 3 句话。"
    )


def run_mrbench(
    agents: list[str],
    *,
    limit: int,
    seed: int,
    tag: str,
) -> dict[str, Any]:
    config = _load_config()
    dataset_rel = config["mrbench"]["dataset"]
    dataset_path = BENCHMARKS_DIR / config["upstream"]["mrbench"] / dataset_rel
    records = json.loads(dataset_path.read_text(encoding="utf-8"))
    indices = _sample_indices(len(records), limit, seed)

    adapter = EduMAISAdapter()
    raw: list[dict[str, Any]] = []
    summaries: dict[str, Any] = {}

    for agent in agents:
        call_count = 0
        error_count = 0
        latency_sum = 0.0
        token_sum = 0
        for sample_no, index in enumerate(indices):
            source = records[index]
            prompt = _build_prompt(source)
            result = adapter.run_agent(
                agent,
                prompt,
                stop=["Student:", "\nTutor:"],
            )
            call_count += 1
            error_count += int(result["status"] != "success")
            latency_sum += float(result.get("latency_ms", 0))
            token_sum += int((result.get("token_usage") or {}).get("total_tokens", 0))
            raw.append(
                {
                    "benchmark": "MRBench",
                    "dataset_file": dataset_rel,
                    "agent": agent,
                    "sample_index": index,
                    "sample_no": sample_no,
                    "conversation_id": source.get("conversation_id", ""),
                    "topic": source.get("Topic", ""),
                    "split": source.get("Split", ""),
                    "data_source": source.get("Data", ""),
                    "input": {
                        "conversation_history": source.get("conversation_history", ""),
                        "ground_truth_solution": source.get("Ground_Truth_Solution", ""),
                    },
                    "adapter_prompt": prompt,
                    "response": result.get("response", ""),
                    "gold_annotations": source.get("anno_llm_responses", {}),
                    "official_scoring_status": "not_available_in_official_repo",
                    "call": result,
                }
            )
        summaries[agent] = {
            "sample_count": len(indices),
            "calls": call_count,
            "errors": error_count,
            "avg_latency_ms": round(latency_sum / call_count, 2) if call_count else 0,
            "total_tokens": token_sum,
            "avg_tokens": round(token_sum / call_count, 2) if call_count else 0,
        }

    raw_path = BENCHMARKS_DIR / "results" / "raw" / f"mrbench_{tag}.jsonl"
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    with raw_path.open("w", encoding="utf-8") as handle:
        for item in raw:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")

    summary = {
        "benchmark": "MRBench",
        "scope": "sampled_generation" if limit < len(records) else "full_generation",
        "dataset_file": dataset_rel,
        "dataset_total": len(records),
        "sample_limit": limit,
        "seed": seed,
        "agents": summaries,
        "official_scoring": {
            "status": "not_available_in_official_repo",
            "dimensions": config["mrbench"]["dimensions"],
            "note": "官方仓库提供人工标注与评分指南，未提供可执行的自动评分程序；本轮不生成伪造总分。",
        },
        "raw_file": str(raw_path.relative_to(BENCHMARKS_DIR)),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    processed_path = BENCHMARKS_DIR / "results" / "processed" / f"mrbench_{tag}.json"
    processed_path.parent.mkdir(parents=True, exist_ok=True)
    processed_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return summary
