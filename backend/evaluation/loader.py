"""测试用例加载、类别分布与测试集版本。"""

from __future__ import annotations

import hashlib
from collections import Counter
from pathlib import Path

from evaluation.schema import (
    CATEGORIES,
    InvalidCaseError,
    dump_case,
    load_case_file,
    validate_case,
)

CASES_DIR = Path(__file__).resolve().parent / "cases"

# 类别 → 文件名；文件名与顺序固定，版本哈希按文件名排序后拼接。
CASE_FILES: dict[str, str] = {
    "课程知识教学": "knowledge_teaching.json",
    "动态教学策略": "dynamic_strategy.json",
    "教学材料生成": "teaching_artifacts.json",
    "先修知识与知识关联": "prerequisite_links.json",
    "个性化教学与错误诊断": "personalized_diagnosis.json",
    "多 Agent 协作与连续学习": "collaboration_growth.json",
    "Agent 成长与回归": "regression_growth.json",
}


def _case_paths(directory: Path) -> list[Path]:
    paths = sorted(
        (path for path in directory.glob("*.json")),
        key=lambda item: item.name,
    )
    known = {name: category for category, name in CASE_FILES.items()}
    unknown = [path.name for path in paths if path.name not in known]
    if unknown:
        raise InvalidCaseError([f"存在未登记的用例文件：{', '.join(unknown)}"])
    return paths


def load_all_cases(directory: str | Path | None = None) -> list[dict]:
    """加载全部用例并做强校验；任何非法用例都会中断加载。"""
    directory = Path(directory) if directory is not None else CASES_DIR
    cases: list[dict] = []
    seen: dict[str, str] = {}
    for path in _case_paths(directory):
        category = next(name for name, file in CASE_FILES.items() if file == path.name)
        for index, case in enumerate(load_case_file(path), start=1):
            if case["category"] != category:
                raise InvalidCaseError(
                    [f"{path.name} 第 {index} 条：category 与文件名不一致"]
                )
            case_id = case["case_id"]
            if case_id in seen:
                raise InvalidCaseError(
                    [f"case_id 重复：{case_id}（{seen[case_id]} 与 {path.name}）"]
                )
            seen[case_id] = path.name
            cases.append(case)
    return cases


def load_cases_by_category(
    directory: str | Path | None = None,
) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = {category: [] for category in CATEGORIES}
    for case in load_all_cases(directory):
        grouped.setdefault(case["category"], []).append(case)
    return grouped


def category_counts(cases: list[dict]) -> dict[str, int]:
    counts = Counter(case["category"] for case in cases)
    return {category: counts.get(category, 0) for category in CATEGORIES}


def validate_dataset(cases: list[dict]) -> list[str]:
    """数据集级校验：类别数量下限、未知类别、case_id 唯一。"""
    errors: list[str] = []
    if not cases:
        return ["测试集为空"]
    counts = category_counts(cases)
    for category, (_, minimum) in CATEGORIES.items():
        if counts.get(category, 0) < minimum:
            errors.append(f"{category} 用例不足：{counts.get(category, 0)} < {minimum}")
    unknown = sorted(set(counts) - set(CATEGORIES))
    if unknown:
        errors.append(f"存在未定义类别：{', '.join(unknown)}")
    ids = [case.get("case_id") for case in cases]
    if len(ids) != len(set(ids)):
        errors.append("case_id 存在重复")
    for index, case in enumerate(cases, start=1):
        problems = validate_case(case)
        if problems:
            errors.extend(f"第 {index} 条：{problem}" for problem in problems)
    return errors


def compute_test_set_version(cases: list[dict]) -> str:
    """测试集版本 = 按 case_id 排序后逐条规范 JSON 拼接的 sha256。"""
    digest = hashlib.sha256()
    for case in sorted(cases, key=lambda item: item["case_id"]):
        digest.update(dump_case(case).encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def dataset_summary(cases: list[dict]) -> dict:
    return {
        "version": compute_test_set_version(cases),
        "total": len(cases),
        "counts": category_counts(cases),
        "difficulties": dict(Counter(case["difficulty"] for case in cases)),
        "sources": dict(Counter(case["source"] for case in cases)),
    }
