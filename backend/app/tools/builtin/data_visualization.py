from __future__ import annotations

import math
from typing import Any

from app.tools.base import ToolDefinition

MAX_POINTS = 5000
CHART_TYPES = ("line", "bar", "scatter", "pie", "histogram", "distribution")
CATEGORICAL_CHARTS = {"line", "bar", "pie"}


def _numbers(values: Any, field: str) -> list[float]:
    if not isinstance(values, list) or not values:
        raise ValueError(f"{field} 必须是非空数字数组")
    if len(values) > MAX_POINTS:
        raise ValueError(f"{field} 最多支持 {MAX_POINTS} 个数据点")
    result: list[float] = []
    for index, item in enumerate(values):
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise ValueError(f"{field}[{index}] 不是数字：{item!r}")
        value = float(item)
        if not math.isfinite(value):
            raise ValueError(f"{field}[{index}] 不是有限数值：{item!r}")
        result.append(value)
    return result


def _round(value: float) -> float:
    return round(value, 10)


def _labels(raw: Any, count: int) -> list[str]:
    if raw is None:
        return [f"第{i + 1}项" for i in range(count)]
    if not isinstance(raw, list) or not all(
        isinstance(item, (str, int, float)) and not isinstance(item, bool) for item in raw
    ):
        raise ValueError("labels 必须是字符串数组")
    if len(raw) != count:
        raise ValueError(f"labels 长度（{len(raw)}）必须与数据长度（{count}）一致")
    return [str(item) for item in raw]


def _summary(values: list[float]) -> dict[str, Any]:
    count = len(values)
    mean = sum(values) / count
    return {
        "count": count,
        "min": _round(min(values)),
        "max": _round(max(values)),
        "mean": _round(mean),
        "sum": _round(sum(values)),
    }


def _auto_bins(count: int) -> int:
    return max(1, min(50, count, math.ceil(math.sqrt(count))))


def _fmt(value: float) -> str:
    return f"{value:.4f}".rstrip("0").rstrip(".")


def _histogram(
    values: list[float], raw_bins: Any, include_density: bool
) -> dict[str, Any]:
    count = len(values)
    if raw_bins is None:
        bins = _auto_bins(count)
    else:
        if isinstance(raw_bins, bool) or not isinstance(raw_bins, int):
            raise ValueError("bins 必须是整数")
        bins = raw_bins
    if not (1 <= bins <= 50):
        raise ValueError("bins 必须在 1 到 50 之间")

    minimum, maximum = min(values), max(values)
    if minimum == maximum:
        edges = [(minimum, minimum)]
    else:
        width = (maximum - minimum) / bins
        edges = [
            (minimum + width * index, minimum + width * (index + 1))
            for index in range(bins)
        ]
        edges[-1] = (edges[-1][0], maximum)

    counts = [0] * len(edges)
    for value in values:
        if minimum == maximum:
            counts[0] += 1
            continue
        index = min(int((value - minimum) / (maximum - minimum) * len(edges)), len(edges) - 1)
        counts[index] += 1

    labels = [
        f"[{_fmt(low)}, {_fmt(high)}{']' if index == len(edges) - 1 else ')'}"
        for index, (low, high) in enumerate(edges)
    ]
    bins_payload = [
        {"lower": _round(low), "upper": _round(high), "count": counts[index]}
        for index, (low, high) in enumerate(edges)
    ]
    series = [{"name": "频数", "data": counts}]
    if include_density:
        total_width = max(maximum - minimum, 1e-12)
        density = [counts[index] / (count * total_width / len(edges)) for index in range(len(edges))]
        series.append({"name": "密度", "data": [_round(item) for item in density]})
    return {
        "chart_type": "histogram" if not include_density else "distribution",
        "labels": labels,
        "bins": bins_payload,
        "series": series,
        "summary": _summary(values),
    }


def _categorical(
    chart_type: str, values: list[float], labels: list[str]
) -> dict[str, Any]:
    if chart_type == "pie":
        total = sum(values)
        items = [
            {
                "label": labels[index],
                "value": _round(value),
                "percent": _round(value / total * 100) if total else 0.0,
            }
            for index, value in enumerate(values)
        ]
        return {
            "chart_type": "pie",
            "labels": labels,
            "items": items,
            "series": [{"name": "占比", "data": [_round(value) for value in values]}],
            "summary": _summary(values),
        }
    return {
        "chart_type": chart_type,
        "labels": labels,
        "series": [
            {"name": "数值", "data": [_round(value) for value in values]}
        ],
        "summary": _summary(values),
    }


def _scatter(x: list[float], y: list[float]) -> dict[str, Any]:
    if len(x) != len(y):
        raise ValueError("scatter 需要长度相同的 x 与 y")
    points = [{"x": _round(xi), "y": _round(yi)} for xi, yi in zip(x, y)]
    return {
        "chart_type": "scatter",
        "points": points,
        "series": [
            {
                "name": "散点",
                "data": [[point["x"], point["y"]] for point in points],
            }
        ],
        "summary": {
            "count": len(points),
            "x_min": min(x),
            "x_max": max(x),
            "y_min": min(y),
            "y_max": max(y),
        },
    }


async def data_visualization(arguments: dict[str, Any]) -> dict[str, Any]:
    chart_type = str(arguments.get("chart_type") or "").strip().lower()
    if chart_type not in CHART_TYPES:
        raise ValueError(f"chart_type 必须是 {'、'.join(CHART_TYPES)} 之一")
    title = str(arguments.get("title") or "").strip()
    if not title:
        raise ValueError("title 不能为空")

    if chart_type == "scatter":
        payload = _scatter(
            _numbers(arguments.get("x"), "x"),
            _numbers(arguments.get("y"), "y"),
        )
    elif chart_type in {"histogram", "distribution"}:
        payload = _histogram(
            _numbers(arguments.get("data"), "data"),
            arguments.get("bins"),
            include_density=chart_type == "distribution",
        )
    else:
        values = _numbers(arguments.get("data"), "data")
        payload = _categorical(
            chart_type, values, _labels(arguments.get("labels"), len(values))
        )

    payload.update(
        {
            "title": title,
            "x_label": str(arguments.get("x_label") or ""),
            "y_label": str(arguments.get("y_label") or ""),
            "render_hint": (
                "直接使用 labels 与 series[].data 渲染折线/柱状图；"
                "饼图使用 items 中的 label/value/percent；"
                "散点使用 points 中的 x/y；直方图使用 bins 与 labels。"
            ),
        }
    )
    return payload


def build_tool() -> ToolDefinition:
    return ToolDefinition(
        name="data_visualization",
        description=(
            "把真实数据转换成前端可直接渲染的图表结构，支持折线图、柱状图、散点图、"
            "饼图、直方图与数据分布图。返回 labels/series/points/bins 等结构化字段，"
            "不返回绘图代码。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "chart_type": {
                    "type": "string",
                    "enum": list(CHART_TYPES),
                    "description": "图表类型",
                },
                "title": {"type": "string", "description": "图表标题"},
                "data": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "折线/柱状/饼图/直方图的数值序列",
                },
                "labels": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "与 data 等长的类目名称；省略时自动生成",
                },
                "x": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "散点图横坐标",
                },
                "y": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "散点图纵坐标",
                },
                "bins": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 50,
                    "description": "直方图分箱数量，默认按数据量自动选择",
                },
                "x_label": {"type": "string", "description": "横轴名称"},
                "y_label": {"type": "string", "description": "纵轴名称"},
            },
            "required": ["chart_type", "title"],
            "additionalProperties": False,
        },
        handler=data_visualization,
        timeout_seconds=5.0,
        category="data",
        risk_level="low",
        security_level="safe",
        tags=["chart", "visualization", "data"],
    )
