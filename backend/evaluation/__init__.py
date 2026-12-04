"""Agent 测试集与自动化评价（第六轮）。

模块边界：

- ``schema``：用例强校验与字段字典；
- ``loader``：加载用例、统计类别分布、计算测试集版本；
- ``rules``（S2）：确定性规则评价；
- ``judge``（S3）：独立模型评价；
- ``runner``（S4）：真实 Harness 执行；
- ``report``（S5）：汇总、版本对比与回归判定。

本包只做评测，不参与线上回答生成，也不修改 Prompt、人格或 Agent 配置。
"""

from __future__ import annotations

from evaluation.loader import (
    CASE_FILES,
    compute_test_set_version,
    load_all_cases,
    load_cases_by_category,
)
from evaluation.schema import CATEGORIES, InvalidCaseError, validate_case

__all__ = [
    "CASE_FILES",
    "CATEGORIES",
    "InvalidCaseError",
    "compute_test_set_version",
    "load_all_cases",
    "load_cases_by_category",
    "validate_case",
]
