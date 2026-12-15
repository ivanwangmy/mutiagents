from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from adapters.edumais_adapter import EduMAISAdapter
from evaluators.ethan_evaluator import aggregate, score_record

BENCHMARKS_DIR = Path(__file__).resolve().parents[1]
CONFIG_PATH = BENCHMARKS_DIR / "configs" / "benchmark_config.yaml"


def run_ethan(*, limit: int, tag: str) -> dict[str, Any]:
    config = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    cases_path = BENCHMARKS_DIR / config["ethan"]["cases"]
    cases = [json.loads(line) for line in cases_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if limit > 0 and limit < len(cases):
        cases = cases[:limit]

    adapter = EduMAISAdapter()
    raw: list[dict[str, Any]] = []
    error_count = 0
    latency_sum = 0.0
    token_sum = 0.0

    for case in cases:
        result = adapter.run_agent("ethan", str(case["prompt"]))
        error_count += int(result["status"] != "success")
        latency_sum += float(result.get("latency_ms", 0))
        token_sum += float((result.get("token_usage") or {}).get("total_tokens", 0))
        evaluation = score_record(case, result.get("response", ""))
        raw.append(
            {
                "benchmark": "EthanRoleBehavior",
                "scope": "independent_local_suite",
                "id": case["id"],
                "category": case["category"],
                "prompt": case["prompt"],
                "keywords": case.get("keywords", []),
                "response": result.get("response", ""),
                "evaluation": evaluation,
                "call": result,
            }
        )

    raw_path = BENCHMARKS_DIR / "results" / "raw" / f"ethan_{tag}.jsonl"
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    with raw_path.open("w", encoding="utf-8") as handle:
        for item in raw:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")

    metrics = aggregate(raw)
    call_count = len(raw)
    summary = {
        "benchmark": "EthanRoleBehavior",
        "scope": "independent_local_suite",
        "dataset": config["ethan"]["cases"],
        "total_cases": call_count,
        "calls": call_count,
        "errors": error_count,
        "avg_latency_ms": round(latency_sum / call_count, 2) if call_count else 0,
        "total_tokens": int(token_sum),
        "avg_tokens": round(token_sum / call_count, 2) if call_count else 0,
        "agents": {"ethan": metrics},
        "official_teaching_score": "not_applicable",
        "raw_file": str(raw_path.relative_to(BENCHMARKS_DIR)),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    processed_path = BENCHMARKS_DIR / "results" / "processed" / f"ethan_{tag}.json"
    processed_path.parent.mkdir(parents=True, exist_ok=True)
    processed_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return summary
