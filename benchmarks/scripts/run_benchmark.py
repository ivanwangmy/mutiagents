from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BENCHMARKS_DIR = Path(__file__).resolve().parents[1]
if str(BENCHMARKS_DIR) not in sys.path:
    sys.path.insert(0, str(BENCHMARKS_DIR))

from evaluators.mrbench_evaluator import build_human_review_csv  # noqa: E402
from evaluators.report_builder import build_all  # noqa: E402
from runners.ethan_runner import run_ethan  # noqa: E402
from runners.mathtutorbench_runner import run_mathtutorbench  # noqa: E402
from runners.mrbench_runner import run_mrbench  # noqa: E402


def parse_agents(raw: str) -> list[str]:
    return [item.strip().lower() for item in raw.split(",") if item.strip()]


def main() -> None:
    parser = argparse.ArgumentParser(description="EduMAIS 第一轮单 Agent Benchmark runner")
    parser.add_argument(
        "--phase",
        choices=["smoke", "phase2", "ethan", "all", "reports"],
        default="smoke",
    )
    parser.add_argument("--agents", default="alex,mia")
    parser.add_argument("--tag", default="baseline")
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mrbench-limit", type=int, default=5)
    parser.add_argument("--mathtutor-limit", type=int, default=5)
    parser.add_argument("--ethan-limit", type=int, default=0)
    args = parser.parse_args()

    agents = parse_agents(args.agents)
    results: dict[str, object] = {}

    if args.phase in {"smoke", "phase2", "all"}:
        mr_limit = 1 if args.phase == "smoke" else args.mrbench_limit
        mt_limit = 1 if args.phase == "smoke" else args.mathtutor_limit
        results["mrbench"] = run_mrbench(agents, limit=mr_limit, seed=args.seed, tag=args.tag)
        raw_path = BENCHMARKS_DIR / "results" / "raw" / f"mrbench_{args.tag}.jsonl"
        review_path = BENCHMARKS_DIR / "results" / "processed" / f"mrbench_human_review_{args.tag}.csv"
        results["mrbench_review_rows"] = build_human_review_csv(raw_path, review_path)
        results["mathtutorbench"] = run_mathtutorbench(
            agents, limit=mt_limit, seed=args.seed, tag=args.tag
        )

    if args.phase in {"smoke", "ethan", "all"}:
        ethan_limit = 5 if args.phase == "smoke" else args.ethan_limit
        results["ethan"] = run_ethan(limit=ethan_limit, tag=args.tag)

    if args.phase in {"smoke", "phase2", "all", "reports"}:
        written = build_all(args.tag)
        results["reports"] = [str(path.relative_to(BENCHMARKS_DIR)) for path in written]

    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
