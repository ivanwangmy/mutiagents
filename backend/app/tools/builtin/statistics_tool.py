from __future__ import annotations

import math
from typing import Any, Iterable

from app.tools.base import ToolDefinition

MAX_VALUES = 5000
MIN_VALUES = 2
ACTION_DESCRIBE = "describe"
ACTION_CORRELATION = "correlation"
ACTION_REGRESSION = "regression"
ACTION_TTEST = "ttest"
ACTIONS = (ACTION_DESCRIBE, ACTION_CORRELATION, ACTION_REGRESSION, ACTION_TTEST)
_BETACF_MAX_ITER = 200
_BETACF_EPS = 3e-14
_FPMIN = 1e-300


def _numbers(values: Any, field: str) -> list[float]:
    """把输入转成有限数值列表，拒绝布尔值、非数字和空数组。"""
    if not isinstance(values, list):
        raise ValueError(f"{field} 必须是数字数组")
    if len(values) < MIN_VALUES:
        raise ValueError(f"{field} 至少需要 {MIN_VALUES} 个数值")
    if len(values) > MAX_VALUES:
        raise ValueError(f"{field} 最多支持 {MAX_VALUES} 个数值")
    result: list[float] = []
    for index, item in enumerate(values):
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise ValueError(f"{field}[{index}] 不是数字：{item!r}")
        value = float(item)
        if not math.isfinite(value):
            raise ValueError(f"{field}[{index}] 不是有限数值：{item!r}")
        result.append(value)
    return result


def _round(value: float, digits: int = 10) -> float:
    return round(value, digits)


def _quantile(ordered: list[float], ratio: float) -> float:
    """线性插值分位数，与 numpy 默认 linear 方法一致。"""
    position = (len(ordered) - 1) * ratio
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[int(position)]
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def _variance(values: list[float], mean: float, sample: bool) -> float:
    divisor = len(values) - 1 if sample else len(values)
    return sum((item - mean) ** 2 for item in values) / divisor


def _mode(values: list[float]) -> list[float]:
    counts: dict[float, int] = {}
    for item in values:
        counts[item] = counts.get(item, 0) + 1
    if not counts:
        return []
    top = max(counts.values())
    if top <= 1:
        return []
    return sorted(item for item, count in counts.items() if count == top)


def _describe(values: list[float]) -> dict[str, Any]:
    ordered = sorted(values)
    count = len(ordered)
    total = sum(ordered)
    mean = total / count
    sample_variance = _variance(ordered, mean, sample=True)
    population_variance = _variance(ordered, mean, sample=False)
    q1 = _quantile(ordered, 0.25)
    q2 = _quantile(ordered, 0.5)
    q3 = _quantile(ordered, 0.75)
    return {
        "action": ACTION_DESCRIBE,
        "count": count,
        "sum": _round(total),
        "mean": _round(mean),
        "median": _round(q2),
        "mode": _round_list(_mode(ordered)),
        "min": _round(ordered[0]),
        "max": _round(ordered[-1]),
        "range": _round(ordered[-1] - ordered[0]),
        "q1": _round(q1),
        "q3": _round(q3),
        "iqr": _round(q3 - q1),
        "variance": _round(sample_variance),
        "std": _round(math.sqrt(sample_variance)),
        "population_variance": _round(population_variance),
        "population_std": _round(math.sqrt(population_variance)),
        "variance_type": "sample",
    }


def _round_list(values: Iterable[float]) -> list[float]:
    return [_round(value) for value in values]


def _parse_xy(arguments: dict[str, Any]) -> tuple[list[float], list[float]]:
    x = _numbers(arguments.get("x"), "x")
    y = _numbers(arguments.get("y"), "y")
    if len(x) != len(y):
        raise ValueError("x 与 y 的长度必须相同")
    return x, y


def _pearson(x: list[float], y: list[float]) -> tuple[float, float, float]:
    """返回 (r, t 统计量, 双尾 p 值)。"""
    n = len(x)
    mean_x = sum(x) / n
    mean_y = sum(y) / n
    sxx = sum((item - mean_x) ** 2 for item in x)
    syy = sum((item - mean_y) ** 2 for item in y)
    if sxx == 0 or syy == 0:
        raise ValueError("x 或 y 的取值全都相同，无法计算相关系数")
    sxy = sum((xi - mean_x) * (yi - mean_y) for xi, yi in zip(x, y))
    r = sxy / math.sqrt(sxx * syy)
    r = max(-1.0, min(1.0, r))
    if abs(r) >= 1.0:
        return r, math.inf, 0.0
    t = r * math.sqrt((n - 2) / (1 - r * r))
    return r, t, _t_p_value(t, n - 2, "two-sided")


def _ranks(values: list[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda index: values[index])
    ranks = [0.0] * len(values)
    position = 0
    while position < len(order):
        end = position
        while end + 1 < len(order) and values[order[end + 1]] == values[order[position]]:
            end += 1
        average_rank = (position + end) / 2 + 1
        for cursor in range(position, end + 1):
            ranks[order[cursor]] = average_rank
        position = end + 1
    return ranks


def _strength(r: float) -> str:
    absolute = abs(r)
    if absolute < 0.3:
        label = "弱"
    elif absolute < 0.5:
        label = "低度"
    elif absolute < 0.7:
        label = "中度"
    else:
        label = "强"
    direction = "正" if r >= 0 else "负"
    return f"{label}{direction}相关"


def _correlation(arguments: dict[str, Any]) -> dict[str, Any]:
    method = str(arguments.get("method") or "pearson").lower()
    if method not in {"pearson", "spearman"}:
        raise ValueError("method 只能是 pearson 或 spearman")
    x, y = _parse_xy(arguments)
    if method == "pearson":
        r, _, p_value = _pearson(x, y)
    else:
        r, _, p_value = _pearson(_ranks(x), _ranks(y))
    return {
        "action": ACTION_CORRELATION,
        "method": method,
        "n": len(x),
        "r": _round(r),
        "p_value": _round(p_value),
        "significant_at_0.05": p_value < 0.05,
        "interpretation": _strength(r),
        "note": "相关不等于因果；p 值基于 t 分布的双尾近似。",
    }


def _regression(arguments: dict[str, Any]) -> dict[str, Any]:
    x, y = _parse_xy(arguments)
    n = len(x)
    mean_x = sum(x) / n
    mean_y = sum(y) / n
    sxx = sum((item - mean_x) ** 2 for item in x)
    if sxx == 0:
        raise ValueError("x 的取值全都相同，无法拟合线性回归")
    sxy = sum((xi - mean_x) * (yi - mean_y) for xi, yi in zip(x, y))
    slope = sxy / sxx
    intercept = mean_y - slope * mean_x
    predicted = [intercept + slope * item for item in x]
    ss_res = sum((yi - pi) ** 2 for yi, pi in zip(y, predicted))
    ss_tot = sum((yi - mean_y) ** 2 for yi in y)
    r2 = 1.0 if ss_tot == 0 else 1 - ss_res / ss_tot
    residual_std = math.sqrt(ss_res / (n - 2)) if n > 2 else 0.0
    return {
        "action": ACTION_REGRESSION,
        "n": n,
        "slope": _round(slope),
        "intercept": _round(intercept),
        "r2": _round(r2),
        "residual_std": _round(residual_std),
        "mean_x": _round(mean_x),
        "mean_y": _round(mean_y),
        "equation": f"y = {_round(slope)} * x + {_round(intercept)}",
        "note": "决定系数 r2 表示模型解释的方差比例，不代表因果关系。",
    }


def _betacf(a: float, b: float, x: float) -> float:
    """正则化不完全 Beta 函数的连分式展开（Numerical Recipes 方案）。"""
    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < _FPMIN:
        d = _FPMIN
    d = 1.0 / d
    h = d
    for m in range(1, _BETACF_MAX_ITER + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < _FPMIN:
            d = _FPMIN
        c = 1.0 + aa / c
        if abs(c) < _FPMIN:
            c = _FPMIN
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < _FPMIN:
            d = _FPMIN
        c = 1.0 + aa / c
        if abs(c) < _FPMIN:
            c = _FPMIN
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < _BETACF_EPS:
            break
    return h


def _regularized_beta(a: float, b: float, x: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    log_front = (
        math.lgamma(a + b)
        - math.lgamma(a)
        - math.lgamma(b)
        + a * math.log(x)
        + b * math.log(1 - x)
    )
    front = math.exp(log_front)
    if x < (a + 1) / (a + b + 2):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1 - x) / b


def _t_p_value(t: float, df: float, alternative: str) -> float:
    """用 t 分布的 CDF 计算 p 值，纯标准库实现（scipy 不可用时无需降级）。"""
    if df <= 0:
        raise ValueError("自由度必须大于 0")
    if math.isinf(t):
        return 0.0
    x = df / (df + t * t)
    tail = _regularized_beta(df / 2.0, 0.5, x)
    if alternative == "two-sided":
        return tail
    cdf = 1.0 - 0.5 * tail if t >= 0 else 0.5 * tail
    if alternative == "greater":
        return 1.0 - cdf
    return cdf


def _mean(values: list[float]) -> float:
    return sum(values) / len(values)


def _variance_of(values: list[float]) -> float:
    mean = _mean(values)
    return sum((item - mean) ** 2 for item in values) / (len(values) - 1)


def _ttest(arguments: dict[str, Any]) -> dict[str, Any]:
    test = str(arguments.get("test") or "one_sample").lower()
    alternative = str(arguments.get("alternative") or "two-sided").lower()
    if alternative not in {"two-sided", "greater", "less"}:
        raise ValueError("alternative 只能是 two-sided、greater 或 less")

    if test == "one_sample":
        data = _numbers(arguments.get("data"), "data")
        popmean = arguments.get("popmean")
        if isinstance(popmean, bool) or not isinstance(popmean, (int, float)):
            raise ValueError("one_sample 检验需要数值型 popmean")
        popmean = float(popmean)
        if not math.isfinite(popmean):
            raise ValueError("popmean 必须是有限数值")
        n = len(data)
        mean = _mean(data)
        std = math.sqrt(_variance_of(data))
        if std == 0:
            raise ValueError("样本标准差为 0，无法进行 t 检验")
        t = (mean - popmean) / (std / math.sqrt(n))
        df = n - 1
        p_value = _t_p_value(t, df, alternative)
        return {
            "action": ACTION_TTEST,
            "test": "one_sample",
            "n": n,
            "t": _round(t),
            "df": df,
            "p_value": _round(p_value),
            "alternative": alternative,
            "mean": _round(mean),
            "mean_difference": _round(mean - popmean),
            "significant_at_0.05": p_value < 0.05,
        }

    x = _numbers(arguments.get("x"), "x")
    y = _numbers(arguments.get("y"), "y")

    if test == "paired":
        if len(x) != len(y):
            raise ValueError("配对检验要求 x 与 y 长度相同")
        differences = [xi - yi for xi, yi in zip(x, y)]
        n = len(differences)
        mean_diff = _mean(differences)
        std_diff = math.sqrt(_variance_of(differences))
        if std_diff == 0:
            raise ValueError("差值的标准差为 0，无法进行配对 t 检验")
        t = mean_diff / (std_diff / math.sqrt(n))
        df = n - 1
        p_value = _t_p_value(t, df, alternative)
        return {
            "action": ACTION_TTEST,
            "test": "paired",
            "n": n,
            "t": _round(t),
            "df": df,
            "p_value": _round(p_value),
            "alternative": alternative,
            "mean_difference": _round(mean_diff),
            "significant_at_0.05": p_value < 0.05,
        }

    if test not in {"independent_welch", "independent_student"}:
        raise ValueError(
            "test 只能是 one_sample、paired、independent_welch 或 independent_student"
        )
    n1, n2 = len(x), len(y)
    mean_x, mean_y = _mean(x), _mean(y)
    var_x, var_y = _variance_of(x), _variance_of(y)
    difference = mean_x - mean_y

    if test == "independent_welch":
        denominator = math.sqrt(var_x / n1 + var_y / n2)
        if denominator == 0:
            raise ValueError("两组数据的方差均为 0，无法进行 t 检验")
        t = difference / denominator
        numerator = (var_x / n1 + var_y / n2) ** 2
        denominator_df = (var_x / n1) ** 2 / (n1 - 1) + (var_y / n2) ** 2 / (n2 - 1)
        df = numerator / denominator_df if denominator_df else min(n1, n2) - 1
    else:
        pooled = ((n1 - 1) * var_x + (n2 - 1) * var_y) / (n1 + n2 - 2)
        if pooled == 0:
            raise ValueError("合并方差为 0，无法进行 t 检验")
        t = difference / math.sqrt(pooled * (1 / n1 + 1 / n2))
        df = n1 + n2 - 2

    return {
        "action": ACTION_TTEST,
        "test": test,
        "n1": n1,
        "n2": n2,
        "t": _round(t),
        "df": _round(df),
        "p_value": _round(_t_p_value(t, df, alternative)),
        "alternative": alternative,
        "mean_difference": _round(difference),
        "significant_at_0.05": _t_p_value(t, df, alternative) < 0.05,
        "note": "独立样本默认使用 Welch 校正（不假设方差齐性）。",
    }


async def statistics(arguments: dict[str, Any]) -> dict[str, Any]:
    action = str(arguments.get("action") or "").strip().lower()
    if action == ACTION_DESCRIBE:
        return _describe(_numbers(arguments.get("data"), "data"))
    if action == ACTION_CORRELATION:
        return _correlation(arguments)
    if action == ACTION_REGRESSION:
        return _regression(arguments)
    if action == ACTION_TTEST:
        return _ttest(arguments)
    raise ValueError(f"action 必须是 {'、'.join(ACTIONS)} 之一")


def build_tool() -> ToolDefinition:
    return ToolDefinition(
        name="statistics",
        description=(
            "真实的统计计算：描述统计（count/mean/median/variance/std/quartiles）、"
            "Pearson 或 Spearman 相关系数、简单线性回归、单样本/配对/独立样本 t 检验。"
            "t 检验的 p 值由标准库实现 t 分布计算，不依赖 scipy。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": list(ACTIONS),
                    "description": "describe=描述统计；correlation=相关系数；regression=线性回归；ttest=显著性检验",
                },
                "data": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "单变量数据，用于 describe 或 one_sample t 检验",
                },
                "x": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "自变量或第一组数据",
                },
                "y": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "因变量或第二组数据",
                },
                "popmean": {
                    "type": "number",
                    "description": "one_sample 检验的总体均值假设值",
                },
                "method": {
                    "type": "string",
                    "enum": ["pearson", "spearman"],
                    "description": "相关系数方法，默认 pearson",
                },
                "test": {
                    "type": "string",
                    "enum": [
                        "one_sample",
                        "paired",
                        "independent_welch",
                        "independent_student",
                    ],
                    "description": "t 检验类型，默认 one_sample",
                },
                "alternative": {
                    "type": "string",
                    "enum": ["two-sided", "greater", "less"],
                    "description": "备择假设方向，默认 two-sided",
                },
            },
            "required": ["action"],
            "additionalProperties": False,
        },
        handler=statistics,
        timeout_seconds=5.0,
        category="data",
        risk_level="low",
        security_level="safe",
        tags=["statistics", "math", "data"],
    )
