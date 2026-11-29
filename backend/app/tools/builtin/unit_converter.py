from __future__ import annotations

import math
from typing import Any

from app.tools.base import ToolDefinition

CATEGORIES = ("length", "area", "volume", "mass", "temperature", "speed", "data", "number")

_UNITS: dict[str, dict[str, float]] = {
    "length": {
        "mm": 0.001,
        "cm": 0.01,
        "m": 1.0,
        "km": 1000.0,
        "inch": 0.0254,
        "foot": 0.3048,
        "yard": 0.9144,
        "mile": 1609.344,
        "nmi": 1852.0,
        "um": 1e-6,
    },
    "area": {
        "mm2": 1e-6,
        "cm2": 1e-4,
        "m2": 1.0,
        "km2": 1e6,
        "hectare": 1e4,
        "acre": 4046.8564224,
        "ft2": 0.09290304,
        "in2": 0.00064516,
        "mu": 666.6666666666666,
    },
    "volume": {
        "ml": 0.001,
        "l": 1.0,
        "m3": 1000.0,
        "cm3": 0.001,
        "gallon": 3.785411784,
        "quart": 0.946352946,
        "cup": 0.2365882365,
        "fl_oz": 0.0295735295625,
        "tbsp": 0.01478676478125,
    },
    "mass": {
        "mg": 1e-6,
        "g": 0.001,
        "kg": 1.0,
        "tonne": 1000.0,
        "pound": 0.45359237,
        "ounce": 0.028349523125,
        "jin": 0.5,
        "stone": 6.35029318,
    },
    "temperature": {"c": 1.0, "f": 1.0, "k": 1.0},
    "speed": {
        "m/s": 1.0,
        "km/h": 1000 / 3600,
        "mph": 0.44704,
        "knot": 0.5144444444444445,
        "ft/s": 0.3048,
    },
    "data": {
        "bit": 0.125,
        "byte": 1.0,
        "kb": 1024.0,
        "mb": 1024.0**2,
        "gb": 1024.0**3,
        "tb": 1024.0**4,
    },
    "number": {
        "个": 1.0,
        "十": 10.0,
        "百": 100.0,
        "千": 1000.0,
        "万": 1e4,
        "十万": 1e5,
        "百万": 1e6,
        "千万": 1e7,
        "亿": 1e8,
        "万亿": 1e12,
    },
}

_ALIASES = {
    # 长度
    "毫米": "mm",
    "厘米": "cm",
    "米": "m",
    "千米": "km",
    "公里": "km",
    "微米": "um",
    "英寸": "inch",
    "英尺": "foot",
    "码": "yard",
    "英里": "mile",
    "海里": "nmi",
    "in": "inch",
    "ft": "foot",
    "yd": "yard",
    "mi": "mile",
    # 面积
    "平方毫米": "mm2",
    "平方厘米": "cm2",
    "平方米": "m2",
    "平方千米": "km2",
    "平方公里": "km2",
    "公顷": "hectare",
    "英亩": "acre",
    "平方英尺": "ft2",
    "平方英寸": "in2",
    "亩": "mu",
    # 体积
    "毫升": "ml",
    "升": "l",
    "立方米": "m3",
    "立方厘米": "cm3",
    "加仑": "gallon",
    "夸脱": "quart",
    "杯": "cup",
    "液量盎司": "fl_oz",
    "汤匙": "tbsp",
    "gal": "gallon",
    "qt": "quart",
    # 质量
    "毫克": "mg",
    "克": "g",
    "千克": "kg",
    "公斤": "kg",
    "吨": "tonne",
    "磅": "pound",
    "盎司": "ounce",
    "斤": "jin",
    "英石": "stone",
    "lb": "pound",
    "oz": "ounce",
    "t": "tonne",
    # 温度
    "摄氏度": "c",
    "华氏度": "f",
    "开尔文": "k",
    "°c": "c",
    "°f": "f",
    "℃": "c",
    "℉": "f",
    # 速度
    "米/秒": "m/s",
    "米每秒": "m/s",
    "千米/小时": "km/h",
    "公里/小时": "km/h",
    "千米每小时": "km/h",
    "公里每小时": "km/h",
    "英里/小时": "mph",
    "英里每小时": "mph",
    "节": "knot",
    "英尺/秒": "ft/s",
    "kph": "km/h",
    # 数据
    "位": "bit",
    "比特": "bit",
    "字节": "byte",
    "千字节": "kb",
    "兆字节": "mb",
    "吉字节": "gb",
    "太字节": "tb",
    "b": "byte",
    # 数量
    "个": "个",
    "万": "万",
    "亿": "亿",
}


def _canonical(unit: Any, category: str) -> str:
    if not isinstance(unit, str) or not unit.strip():
        raise ValueError(f"{category} 的单位必须是非空字符串")
    normalized = unit.strip().lower().replace(" ", "")
    normalized = _ALIASES.get(normalized, normalized)
    if normalized not in _UNITS[category]:
        raise ValueError(
            f"{category} 不支持单位 {unit}，可选：{', '.join(sorted(_UNITS[category]))}"
        )
    return normalized


def _round(value: float) -> float:
    return round(value, 10)


def _to_celsius(value: float, unit: str) -> float:
    if unit == "c":
        return value
    if unit == "f":
        return (value - 32) * 5 / 9
    return value - 273.15


def _from_celsius(value: float, unit: str) -> float:
    if unit == "c":
        return value
    if unit == "f":
        return value * 9 / 5 + 32
    return value + 273.15


async def unit_converter(arguments: dict[str, Any]) -> dict[str, Any]:
    category = str(arguments.get("category") or "").strip().lower()
    if category not in CATEGORIES:
        raise ValueError(f"category 必须是 {'、'.join(CATEGORIES)} 之一")

    value = arguments.get("value")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("value 必须是数字")
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("value 必须是有限数值")

    source = _canonical(arguments.get("from_unit"), category)
    target = _canonical(arguments.get("to_unit"), category)

    if category == "temperature":
        converted = _round(_from_celsius(_to_celsius(value, source), target))
        note = "温度换算基于摄氏度作为中间基准。"
        factor = None
    else:
        factor = _UNITS[category][source] / _UNITS[category][target]
        converted = _round(value * factor)
        note = ""

    if category == "data":
        note = "KB/MB/GB/TB 使用 1024 进制；bit 按 1 byte = 8 bit 换算。"
    elif category == "number":
        note = "数量单位按十进制换算（万=10^4，亿=10^8）。"

    return {
        "category": category,
        "input": {"value": _round(value), "unit": source},
        "output": {"value": converted, "unit": target},
        "conversion_factor": _round(factor) if factor is not None else None,
        "formula": f"{_round(value)} {source} = {converted} {target}",
        "note": note,
    }


def build_tool() -> ToolDefinition:
    return ToolDefinition(
        name="unit_converter",
        description=(
            "真实单位换算：长度、面积、体积、质量、温度、速度、数据容量与万/亿等数量单位。"
            "支持英文符号与常见中文名称（如 公里、斤、亩、摄氏度、GB）。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "category": {
                    "type": "string",
                    "enum": list(CATEGORIES),
                    "description": "单位类别",
                },
                "value": {"type": "number", "description": "待换算的数值"},
                "from_unit": {"type": "string", "description": "原单位，如 km、斤、摄氏度"},
                "to_unit": {"type": "string", "description": "目标单位，如 m、kg、f"},
            },
            "required": ["category", "value", "from_unit", "to_unit"],
            "additionalProperties": False,
        },
        handler=unit_converter,
        timeout_seconds=3.0,
        category="math",
        risk_level="low",
        security_level="safe",
        tags=["conversion", "units", "math"],
    )
