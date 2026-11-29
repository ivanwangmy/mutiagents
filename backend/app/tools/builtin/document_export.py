from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from app.tools.base import ToolDefinition
from app.tools.files.policy import (
    FileAccessError,
    export_root,
    relative_label,
)

_INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED_NAMES = {
    "con",
    "prn",
    "aux",
    "nul",
    *(f"com{index}" for index in range(1, 10)),
    *(f"lpt{index}" for index in range(1, 10)),
}
_FORMATS = {"md": ".md", "txt": ".txt"}
MAX_CONTENT_CHARS = 200_000


def safe_filename(raw: Any, file_format: str) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("filename 必须是非空字符串")
    name = Path(raw.strip().replace("\\", "/")).name
    name = _INVALID_CHARS.sub("_", name).strip(" .")
    stem, suffix = os.path.splitext(name)
    if not stem:
        raise ValueError("filename 不合法：清洗后为空")
    if stem.lower() in _RESERVED_NAMES:
        stem = f"_{stem}"
    if len(stem) > 100:
        stem = stem[:100]
    expected = _FORMATS[file_format]
    if suffix.lower() not in {".md", ".markdown", ".txt"}:
        suffix = expected
    elif expected == ".md" and suffix.lower() == ".markdown":
        suffix = ".md"
    return f"{stem}{suffix}"


async def document_export(arguments: dict[str, Any]) -> dict[str, Any]:
    file_format = arguments.get("format", "md")
    if file_format not in _FORMATS:
        raise ValueError("format 必须是 md 或 txt")
    content = arguments.get("content")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("content 必须是非空字符串")
    if len(content) > MAX_CONTENT_CHARS:
        raise ValueError(f"content 超过上限（{MAX_CONTENT_CHARS} 字符）")
    title = arguments.get("title")
    if title is not None and not isinstance(title, str):
        raise ValueError("title 必须是字符串")

    filename = safe_filename(arguments.get("filename"), file_format)
    directory = export_root()
    directory.mkdir(parents=True, exist_ok=True)
    target = (directory / filename).resolve()
    if directory not in target.parents:
        raise FileAccessError("导出路径越权，已拒绝写入")

    body = content
    if isinstance(title, str) and title.strip():
        heading = f"# {title.strip()}" if file_format == "md" else title.strip()
        if not body.lstrip().startswith(heading):
            body = f"{heading}\n\n{body}"

    target.write_text(body, encoding="utf-8", newline="\n")
    size = target.stat().st_size
    return {
        "filename": target.name,
        "path": relative_label(target, directory.parent),
        "absolute_path": str(target),
        "format": file_format,
        "bytes": size,
        "chars": len(body),
        "note": (
            "文件已真实写入授权目录下的导出目录；内容来自本次提交的文本，"
            "不代表事实已核实。"
        ),
    }


def build_tool() -> ToolDefinition:
    return ToolDefinition(
        name="document_export",
        description=(
            "把分析结果导出为 Markdown 或 TXT 文件，写入授权目录下的固定导出目录。"
            "文件名会被清洗，禁止路径穿越；只写入本次提交的文本内容。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "filename": {
                    "type": "string",
                    "description": "导出文件名，如 营收分析报告；扩展名按 format 自动校正",
                },
                "content": {"type": "string", "description": "要写入文件的正文"},
                "format": {
                    "type": "string",
                    "enum": ["md", "txt"],
                    "default": "md",
                    "description": "导出格式",
                },
                "title": {
                    "type": "string",
                    "description": "可选标题；提供时作为首行标题写入",
                },
            },
            "required": ["filename", "content"],
            "additionalProperties": False,
        },
        handler=document_export,
        timeout_seconds=10.0,
        category="file",
        risk_level="medium",
        security_level="restricted",
        tags=["file", "export", "markdown", "txt"],
    )
