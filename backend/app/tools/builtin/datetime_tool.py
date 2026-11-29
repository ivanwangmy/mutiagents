from __future__ import annotations

import calendar
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.tools.base import ToolDefinition, ToolResult

WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def _tz(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or "Asia/Shanghai")
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"未知时区：{name}") from exc


def _shift(value: datetime, amount: int, unit: str) -> datetime:
    if unit == "seconds":
        return value + timedelta(seconds=amount)
    if unit == "minutes":
        return value + timedelta(minutes=amount)
    if unit == "hours":
        return value + timedelta(hours=amount)
    if unit == "days":
        return value + timedelta(days=amount)
    if unit == "weeks":
        return value + timedelta(weeks=amount)
    if unit in {"months", "years"}:
        months = amount if unit == "months" else amount * 12
        index = value.month - 1 + months
        year = value.year + index // 12
        month = index % 12 + 1
        day = min(value.day, calendar.monthrange(year, month)[1])
        return value.replace(year=year, month=month, day=day)
    raise ValueError("unit 必须是 seconds/minutes/hours/days/weeks/months/years 之一")


def _parse_iso(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"时间格式无效：{value}") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


async def datetime_tool(arguments: dict[str, Any]) -> Any:
    action = arguments.get("action", "now")
    if action == "now":
        zone = _tz(arguments.get("timezone"))
        now = datetime.now(zone)
        return {
            "timezone": str(zone),
            "iso": now.isoformat(timespec="seconds"),
            "date": now.strftime("%Y-%m-%d"),
            "time": now.strftime("%H:%M:%S"),
            "weekday": WEEKDAYS[now.weekday()],
            "timestamp": int(now.timestamp()),
        }
    if action == "diff":
        start = _parse_iso(str(arguments.get("start", "")))
        end = _parse_iso(str(arguments.get("end", "")))
        delta: timedelta = end - start
        return {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "days": delta.days,
            "hours": round(delta.total_seconds() / 3600, 2),
            "seconds": int(delta.total_seconds()),
            "direction": "after" if delta.total_seconds() >= 0 else "before",
        }
    if action == "convert":
        value = _parse_iso(str(arguments.get("value", "")))
        zone = _tz(arguments.get("timezone"))
        converted = value.astimezone(zone)
        return {
            "source": value.isoformat(),
            "timezone": str(zone),
            "iso": converted.isoformat(timespec="seconds"),
            "weekday": WEEKDAYS[converted.weekday()],
        }
    if action == "add":
        value = _parse_iso(str(arguments.get("value", "")))
        amount = arguments.get("amount")
        if not isinstance(amount, int) or isinstance(amount, bool):
            raise ValueError("add 的 amount 必须是整数")
        unit = str(arguments.get("unit", "days"))
        shifted = _shift(value, amount, unit)
        return {
            "source": value.isoformat(),
            "amount": amount,
            "unit": unit,
            "iso": shifted.isoformat(timespec="seconds"),
            "date": shifted.strftime("%Y-%m-%d"),
            "weekday": WEEKDAYS[shifted.weekday()],
        }
    if action == "format":
        value = _parse_iso(str(arguments.get("value", "")))
        zone = _tz(arguments.get("timezone"))
        pattern = str(arguments.get("pattern") or "%Y-%m-%d %H:%M:%S")
        if len(pattern) > 64:
            raise ValueError("pattern 不能超过 64 字符")
        local = value.astimezone(zone)
        return {
            "source": value.isoformat(),
            "timezone": str(zone),
            "pattern": pattern,
            "formatted": local.strftime(pattern),
            "weekday": WEEKDAYS[local.weekday()],
        }
    raise ValueError("action 必须是 now / diff / convert / add / format 之一")


def build_tool() -> ToolDefinition:
    return ToolDefinition(
        name="datetime",
        description=(
            "日期时间工具：查询当前时间、计算时间间隔、时区转换、"
            "按天/月/年等单位做日期加减，以及自定义格式输出。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["now", "diff", "convert", "add", "format"],
                    "description": (
                        "now=当前时间；diff=时间差；convert=时区转换；"
                        "add=日期加减；format=自定义格式"
                    ),
                },
                "timezone": {"type": "string", "description": "IANA 时区，如 Asia/Shanghai"},
                "start": {"type": "string", "description": "diff 的起始时间（ISO 8601）"},
                "end": {"type": "string", "description": "diff 的结束时间（ISO 8601）"},
                "value": {
                    "type": "string",
                    "description": "convert/add/format 的原始时间（ISO 8601）",
                },
                "amount": {
                    "type": "integer",
                    "description": "add 的偏移量，可为负数",
                },
                "unit": {
                    "type": "string",
                    "enum": [
                        "seconds",
                        "minutes",
                        "hours",
                        "days",
                        "weeks",
                        "months",
                        "years",
                    ],
                    "description": "add 的时间单位",
                },
                "pattern": {
                    "type": "string",
                    "maxLength": 64,
                    "description": "format 的 strftime 格式，如 %Y年%m月%d日",
                },
            },
            "required": ["action"],
            "additionalProperties": False,
        },
        handler=datetime_tool,
        timeout_seconds=3.0,
        category="datetime",
        risk_level="low",
        security_level="safe",
        tags=["time", "timezone"],
    )


def error_result(message: str) -> ToolResult:
    return ToolResult(ok=False, error=message)
