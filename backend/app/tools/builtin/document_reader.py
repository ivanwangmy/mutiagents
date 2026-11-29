from __future__ import annotations

from typing import Any

from docx import Document

from app.tools.base import ToolDefinition
from app.tools.files.policy import (
    FileAccessError,
    ensure_readable_file,
    relative_label,
    resolve_path,
)

DOCX_SUFFIXES = {".docx"}


def _isoformat(value: Any) -> str | None:
    if value is None:
        return None
    try:
        return value.isoformat()
    except AttributeError:
        return str(value)


def _heading_level(paragraph: Any) -> int:
    style = getattr(paragraph.style, "name", "") or ""
    lowered = style.lower()
    if not lowered.startswith("heading"):
        return 0
    digits = "".join(char for char in lowered if char.isdigit())
    return int(digits) if digits else 1


async def document_reader(arguments: dict[str, Any]) -> dict[str, Any]:
    max_chars = arguments.get("max_chars", 6000)
    if isinstance(max_chars, bool) or not isinstance(max_chars, int):
        raise ValueError("max_chars 必须是整数")
    if not 200 <= max_chars <= 20000:
        raise ValueError("max_chars 必须在 200 到 20000 之间")
    include_tables = arguments.get("include_tables", True)
    if not isinstance(include_tables, bool):
        raise ValueError("include_tables 必须是布尔值")

    path, root = resolve_path(arguments.get("path"))
    ensure_readable_file(path, suffixes=DOCX_SUFFIXES)

    try:
        document = Document(str(path))
    except Exception as exc:  # noqa: BLE001 - 非法或损坏 docx
        raise FileAccessError(f"无法解析 DOCX 文件：{type(exc).__name__}") from exc

    paragraphs: list[str] = []
    headings: list[dict[str, Any]] = []
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if not text:
            continue
        level = _heading_level(paragraph)
        if level:
            headings.append({"level": level, "text": text})
        paragraphs.append(text)

    tables: list[dict[str, Any]] = []
    if include_tables:
        for index, table in enumerate(document.tables[:3]):
            rows = [
                [cell.text.strip() for cell in row.cells][:10]
                for row in table.rows[:20]
            ]
            tables.append(
                {
                    "index": index,
                    "row_count": len(table.rows),
                    "column_count": len(table.columns),
                    "rows": rows,
                }
            )

    content = "\n".join(paragraphs)
    truncated = len(content) > max_chars
    properties = document.core_properties
    title = (properties.title or "").strip() or (
        headings[0]["text"] if headings else path.stem
    )
    return {
        "path": relative_label(path, root),
        "title": title,
        "author": (properties.author or "").strip() or None,
        "created_at": _isoformat(properties.created),
        "modified_at": _isoformat(properties.modified),
        "paragraph_count": len(paragraphs),
        "headings": headings[:20],
        "table_count": len(document.tables),
        "tables": tables,
        "content": content[:max_chars],
        "total_chars": len(content),
        "truncated": truncated,
        "note": (
            "正文来自 DOCX 段落文本；表格单独返回，最多 3 个表、20 行 × 10 列。"
            if include_tables
            else "正文来自 DOCX 段落文本；本次未返回表格。"
        ),
    }


def build_tool() -> ToolDefinition:
    return ToolDefinition(
        name="document_reader",
        description=(
            "读取授权目录内的 DOCX 文档，返回正文段落、标题结构、文档属性与表格内容。"
            "不执行文档中的宏或脚本。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "授权目录内的 DOCX 路径"},
                "max_chars": {
                    "type": "integer",
                    "minimum": 200,
                    "maximum": 20000,
                    "default": 6000,
                    "description": "返回正文的最大字符数",
                },
                "include_tables": {
                    "type": "boolean",
                    "default": True,
                    "description": "是否解析表格内容",
                },
            },
            "required": ["path"],
            "additionalProperties": False,
        },
        handler=document_reader,
        timeout_seconds=15.0,
        category="file",
        risk_level="medium",
        security_level="restricted",
        max_retries=1,
        tags=["file", "docx", "reader", "document"],
    )
