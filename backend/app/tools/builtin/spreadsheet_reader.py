from __future__ import annotations

import csv
import datetime as dt
import io
import re
from statistics import mean
from typing import Any

from openpyxl import load_workbook

from app.tools.base import ToolDefinition
from app.tools.files.policy import (
    FileAccessError,
    ensure_readable_file,
    relative_label,
    resolve_path,
)

SPREADSHEET_SUFFIXES = {".csv", ".xlsx"}
MAX_SCAN_ROWS = 20000


def _cell(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, dt.datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, (dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def _infer_type(values: list[Any]) -> str:
    present = [value for value in values if value is not None and value != ""]
    if not present:
        return "empty"

    def is_int(value: Any) -> bool:
        if isinstance(value, bool):
            return False
        if isinstance(value, int):
            return True
        if isinstance(value, float):
            return value.is_integer()
        if isinstance(value, str):
            try:
                float(value.replace(",", ""))
                return float(value.replace(",", "")).is_integer()
            except ValueError:
                return False
        return False

    def is_float(value: Any) -> bool:
        if isinstance(value, bool):
            return False
        if isinstance(value, (int, float)):
            return True
        if isinstance(value, str):
            try:
                float(value.replace(",", ""))
                return True
            except ValueError:
                return False
        return False

    if all(is_int(value) for value in present):
        return "integer"
    if all(is_float(value) for value in present):
        return "number"
    if all(isinstance(value, bool) for value in present):
        return "boolean"
    return "text"


def _numeric_stats(values: list[Any]) -> dict[str, Any] | None:
    numbers: list[float] = []
    for value in values:
        if isinstance(value, bool) or value is None:
            continue
        if isinstance(value, (int, float)):
            numbers.append(float(value))
        elif isinstance(value, str):
            try:
                numbers.append(float(value.replace(",", "")))
            except ValueError:
                continue
    if not numbers:
        return None
    return {
        "count": len(numbers),
        "min": round(min(numbers), 6),
        "max": round(max(numbers), 6),
        "mean": round(mean(numbers), 6),
    }


_NUMERIC_TEXT = re.compile(r"^-?\d+(?:\.\d+)?$")


def _coerce_csv_cell(value: str) -> Any:
    """CSV 单元格按数值类型还原，但保留 007 这类带前导零的编号文本。"""
    text = value.strip()
    if not text or len(text) > 15 or not _NUMERIC_TEXT.match(text):
        return text
    if text.lstrip("-").startswith("0") and text not in {"0"} and not text.startswith(
        "0."
    ):
        return text
    number = float(text)
    return int(number) if number.is_integer() else number


def _read_csv(path: Any) -> tuple[list[list[Any]], str, str]:
    raw = path.read_bytes()
    encoding = "utf-8-sig"
    text = ""
    for candidate in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            text = raw.decode(candidate)
            encoding = candidate
            break
        except UnicodeDecodeError:
            continue
    if not text:
        raise FileAccessError("无法识别 CSV 文件编码")

    sample = text[:8192]
    delimiter = ","
    try:
        delimiter = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        delimiter = ","

    rows: list[list[Any]] = []
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    for index, row in enumerate(reader):
        if index >= MAX_SCAN_ROWS:
            break
        rows.append([_coerce_csv_cell(cell) for cell in row])
    return rows, delimiter, encoding


def _read_xlsx(path: Any, sheet: str | None) -> tuple[list[list[Any]], str, list[str]]:
    try:
        workbook = load_workbook(filename=str(path), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001 - 非法或损坏 xlsx
        raise FileAccessError(f"无法解析 XLSX 文件：{type(exc).__name__}") from exc
    try:
        sheet_names = list(workbook.sheetnames)
        if not sheet_names:
            raise FileAccessError("XLSX 文件不包含任何工作表")
        target = sheet or sheet_names[0]
        if target not in sheet_names:
            raise FileAccessError(
                f"工作表 {target} 不存在，可选：{'、'.join(sheet_names)}"
            )
        worksheet = workbook[target]
        rows: list[list[Any]] = []
        for index, row in enumerate(worksheet.iter_rows(values_only=True)):
            if index >= MAX_SCAN_ROWS:
                break
            rows.append([_cell(value) for value in row])
    finally:
        workbook.close()
    return rows, target, sheet_names


def _shape(
    rows: list[list[Any]], *, max_rows: int, max_cols: int
) -> dict[str, Any]:
    non_empty = [row for row in rows if any(cell not in (None, "") for cell in row)]
    if not non_empty:
        raise FileAccessError("表格没有可读取的数据行")

    first = non_empty[0]
    header_like = (
        all(isinstance(cell, str) for cell in first if cell not in (None, ""))
        and len({str(cell).strip() for cell in first if cell not in (None, "")})
        == len([cell for cell in first if cell not in (None, "")])
    )
    if header_like:
        headers_raw = first
        data_rows = non_empty[1:]
    else:
        width = max(len(row) for row in non_empty)
        headers_raw = [f"column_{index + 1}" for index in range(width)]
        data_rows = non_empty

    width = min(max_cols, max(len(row) for row in data_rows) if data_rows else len(headers_raw))
    headers: list[str] = []
    for index in range(width):
        raw = headers_raw[index] if index < len(headers_raw) else None
        name = str(raw).strip() if raw not in (None, "") else f"column_{index + 1}"
        headers.append(name)

    returned = data_rows[:max_rows]
    records: list[dict[str, Any]] = []
    for row in returned:
        record: dict[str, Any] = {}
        for index, header in enumerate(headers):
            record[header] = row[index] if index < len(row) else None
        records.append(record)

    columns: list[dict[str, Any]] = []
    for index, header in enumerate(headers):
        values = [row[index] if index < len(row) else None for row in data_rows]
        non_null = [value for value in values if value not in (None, "")]
        column_type = _infer_type(non_null)
        item: dict[str, Any] = {
            "name": header,
            "type": column_type,
            "non_null": len(non_null),
            "missing": len(values) - len(non_null),
        }
        if column_type in {"integer", "number"}:
            stats = _numeric_stats(non_null)
            if stats:
                item["stats"] = stats
        columns.append(item)

    return {
        "headers": headers,
        "rows": records,
        "columns": columns,
        "total_rows": len(data_rows),
        "column_count": width,
        "truncated": len(data_rows) > len(returned),
    }


async def spreadsheet_reader(arguments: dict[str, Any]) -> dict[str, Any]:
    max_rows = arguments.get("max_rows", 50)
    if isinstance(max_rows, bool) or not isinstance(max_rows, int):
        raise ValueError("max_rows 必须是整数")
    if not 1 <= max_rows <= 500:
        raise ValueError("max_rows 必须在 1 到 500 之间")
    max_cols = arguments.get("max_cols", 30)
    if isinstance(max_cols, bool) or not isinstance(max_cols, int):
        raise ValueError("max_cols 必须是整数")
    if not 1 <= max_cols <= 100:
        raise ValueError("max_cols 必须在 1 到 100 之间")
    sheet = arguments.get("sheet")
    if sheet is not None and not isinstance(sheet, str):
        raise ValueError("sheet 必须是字符串")

    path, root = resolve_path(arguments.get("path"))
    ensure_readable_file(path, suffixes=SPREADSHEET_SUFFIXES)
    suffix = path.suffix.lower()

    delimiter: str | None = None
    encoding: str | None = None
    sheet_names: list[str] = []
    if suffix == ".csv":
        rows, delimiter, encoding = _read_csv(path)
        active_sheet = None
        file_format = "csv"
    else:
        rows, active_sheet, sheet_names = _read_xlsx(path, sheet)
        file_format = "xlsx"

    shaped = _shape(rows, max_rows=max_rows, max_cols=max_cols)
    return {
        "path": relative_label(path, root),
        "format": file_format,
        "sheet": active_sheet,
        "sheet_names": sheet_names,
        "delimiter": delimiter,
        "encoding": encoding,
        **shaped,
        "note": (
            "表头由首行推断；若首行并非表头，字段名会保持原值，请结合 rows 判断。"
            "数据类型与统计基于返回前列的全部数据行计算。"
        ),
    }


def build_tool() -> ToolDefinition:
    return ToolDefinition(
        name="spreadsheet_reader",
        description=(
            "读取授权目录内的 XLSX / CSV，自动识别表头、每列数据类型，"
            "并对数值列给出 min/max/mean 等基本统计。可指定工作表。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "授权目录内的 XLSX 或 CSV 路径"},
                "sheet": {
                    "type": "string",
                    "description": "XLSX 工作表名称；缺省使用第一个工作表",
                },
                "max_rows": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 500,
                    "default": 50,
                    "description": "返回的数据行数上限（不含表头）",
                },
                "max_cols": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 100,
                    "default": 30,
                    "description": "返回的列数上限",
                },
            },
            "required": ["path"],
            "additionalProperties": False,
        },
        handler=spreadsheet_reader,
        timeout_seconds=20.0,
        category="file",
        risk_level="medium",
        security_level="restricted",
        max_retries=1,
        tags=["file", "xlsx", "csv", "spreadsheet", "reader"],
    )
