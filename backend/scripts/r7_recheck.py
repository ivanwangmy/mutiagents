"""用同一份真实运行记录重新计算场景检查（不重新调用模型）。

仅用于修正检查规则的字面偏差（例如 S2 的同义表达），不改变任何原始回答与指标。
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.getcwd())
sys.path.insert(0, str(Path(__file__).resolve().parent))

import r7_acceptance as acc  # noqa: E402

SUMMARY = Path("data/r7_acceptance/summary.json")


async def main() -> None:
    data = json.loads(SUMMARY.read_text(encoding="utf-8"))
    scenario_map = {item["id"]: item for item in acc.SCENARIOS}
    for entry in data["scenarios"]:
        scenario = scenario_map[entry["id"]]
        if entry["id"] == "S8":
            payload = entry["result"]["student1"]
            extra = {
                "student1_context": entry["result"]["student1"]["teaching_context"],
                "student2_context": entry["result"]["student2"]["teaching_context"],
                "student1_id": entry["result"]["student1"]["teaching_context"].get("user_id"),
                "student2_id": entry["result"]["student2"]["teaching_context"].get("user_id"),
            }
        else:
            payload = entry["result"]
            extra = {}
        entry["checks"] = await acc._scenario_checks(scenario, payload, extra)
        entry["passed"] = all(item["passed"] for item in entry["checks"])
    data["checks_passed"] = sum(
        1 for entry in data["scenarios"] for c in entry["checks"] if c["passed"]
    )
    data["checks_total"] = sum(len(entry["checks"]) for entry in data["scenarios"])
    data["passed"] = all(entry["passed"] for entry in data["scenarios"])
    SUMMARY.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print("checks", data["checks_passed"], "/", data["checks_total"])
    for entry in data["scenarios"]:
        failed = [c["name"] for c in entry["checks"] if not c["passed"]]
        print(entry["id"], "PASS" if entry["passed"] else "FAIL", failed)


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())
