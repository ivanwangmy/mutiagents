from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

DIMENSIONS = [
    "Mistake_Identification",
    "Mistake_Location",
    "Revealing_of_the_Answer",
    "Providing_Guidance",
    "Actionability",
    "Coherence",
    "Tutor_Tone",
    "Humanlikeness",
]


def build_human_review_csv(raw_path: Path, output_path: Path) -> int:
    """把生成结果整理成人工标注表；评分列留空，避免模拟官方评分。"""
    rows: list[dict[str, Any]] = []
    with raw_path.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            item = json.loads(line)
            row = {
                "conversation_id": item.get("conversation_id", ""),
                "agent": item.get("agent", ""),
                "sample_index": item.get("sample_index", ""),
                "topic": item.get("topic", ""),
                "generated_response": item.get("response", ""),
                "call_status": (item.get("call") or {}).get("status", ""),
                "model": (item.get("call") or {}).get("model", ""),
            }
            for dimension in DIMENSIONS:
                row[dimension] = ""
            rows.append(row)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]) if rows else ["conversation_id"])
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)
