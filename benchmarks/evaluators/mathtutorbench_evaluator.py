from __future__ import annotations

from typing import Any

OFFICIAL_METRIC_OWNER = "MathTutorBench Task.compute_metrics"


def metric_table(summary: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for task_name, agents in (summary.get("tasks") or {}).items():
        for agent, values in agents.items():
            row = {
                "task": task_name,
                "agent": agent,
                "n": values.get("n", 0),
                "errors": values.get("errors", 0),
                "avg_latency_ms": values.get("avg_latency_ms", 0),
                "avg_tokens": values.get("avg_tokens", 0),
            }
            row.update(values.get("official_metrics") or {})
            rows.append(row)
    return rows


def supplement_table(summary: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for task_name, agents in (summary.get("tasks") or {}).items():
        for agent, values in agents.items():
            rows.append(
                {
                    "task": task_name,
                    "agent": agent,
                    "avg_latency_ms": values.get("avg_latency_ms", 0),
                    "avg_tokens": values.get("avg_tokens", 0),
                    "errors": values.get("errors", 0),
                }
            )
    return rows
