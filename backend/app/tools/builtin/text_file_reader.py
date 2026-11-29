from __future__ import annotations

import re
from typing import Any

from app.tools.base import ToolDefinition
from app.tools.files.policy import (
    TEXT_SUFFIXES,
    ensure_readable_file,
    read_text,
    relative_label,
    resolve_path,
)

_HEADING = re.compile(r"^(#{1,6})\s+(.+)$", re.MULTILINE)


async def text_file_reader(arguments: dict[str, Any]) -> dict[str, Any]:
    max_chars = arguments.get("max_chars", 4000)
    if isinstance(max_chars, bool) or not isinstance(max_chars, int):
        raise ValueError("max_chars 必须是整数")
    if not 200 <= max_chars <= 20000:
        raise ValueError("max_chars 必须在 200 到 20000 之间")

    path, root = resolve_path(arguments.get("path"))
    ensure_readable_file(path, suffixes=TEXT_SUFFIXES)
    text, encoding = read_text(path)
    lines = text.splitlines()
    headings = [
        {"level": len(match.group(1)), "text": match.group(2).strip()}
        for match in _HEADING.finditer(text)
    ][:20]
    title = headings[0]["text"] if headings else next(
        (line.strip()[:120] for line in lines if line.strip()), path.stem
    )
    truncated = len(text) > max_chars
    return {
        "path": relative_label(path, root),
        "title": title,
        "format": "markdown" if path.suffix.lower() in {".md", ".markdown"} else "text",
        "encoding": encoding,
        "content": text[:max_chars],
        "total_chars": len(text),
        "line_count": len(lines),
        "headings": headings,
        "truncated": truncated,
        "note": (
            "内容来自真实文件读取；截断时只返回开头部分。"
            if truncated
            else "内容来自真实文件读取。"
        ),
    }


def build_tool() -> ToolDefinition:
    return ToolDefinition(
        name="text_file_reader",
        description=(
            "读取授权目录内的 TXT / Markdown 文本文件，返回标题、正文、编码、"
            "行数与 Markdown 标题结构。路径必须在已配置的授权目录内。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "文件路径：授权目录内的相对路径，或授权目录内的绝对路径",
                },
                "max_chars": {
                    "type": "integer",
                    "minimum": 200,
                    "maximum": 20000,
                    "default": 4000,
                    "description": "返回正文的最大字符数",
                },
            },
            "required": ["path"],
            "additionalProperties": False,
        },
        handler=text_file_reader,
        timeout_seconds=5.0,
        category="file",
        risk_level="medium",
        security_level="restricted",
        tags=["file", "text", "markdown", "reader"],
    )
