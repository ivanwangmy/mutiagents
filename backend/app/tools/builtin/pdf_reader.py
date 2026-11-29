from __future__ import annotations

from typing import Any

from pypdf import PdfReader

from app.tools.base import ToolDefinition
from app.tools.files.policy import (
    FileAccessError,
    ensure_readable_file,
    relative_label,
    resolve_path,
)

PDF_SUFFIXES = {".pdf"}


def _metadata_value(reader: PdfReader, key: str) -> str | None:
    try:
        metadata = reader.metadata
    except Exception:  # noqa: BLE001 - 损坏的元数据不应阻断正文提取
        return None
    if not metadata:
        return None
    value = metadata.get(key)
    if value is None:
        return None
    text = str(value).strip()
    return text or None


async def pdf_reader(arguments: dict[str, Any]) -> dict[str, Any]:
    max_chars = arguments.get("max_chars", 6000)
    if isinstance(max_chars, bool) or not isinstance(max_chars, int):
        raise ValueError("max_chars 必须是整数")
    if not 200 <= max_chars <= 20000:
        raise ValueError("max_chars 必须在 200 到 20000 之间")
    max_pages = arguments.get("max_pages", 20)
    if isinstance(max_pages, bool) or not isinstance(max_pages, int):
        raise ValueError("max_pages 必须是整数")
    if not 1 <= max_pages <= 60:
        raise ValueError("max_pages 必须在 1 到 60 之间")

    path, root = resolve_path(arguments.get("path"))
    ensure_readable_file(path, suffixes=PDF_SUFFIXES)

    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted:
            try:
                unlocked = reader.decrypt("")
            except Exception as exc:  # noqa: BLE001 - 加密 PDF 明确报错
                raise FileAccessError("PDF 已加密，无法读取正文") from exc
            if not unlocked:
                raise FileAccessError("PDF 已加密且需要密码，无法读取正文")
        page_count = len(reader.pages)
    except FileAccessError:
        raise
    except Exception as exc:  # noqa: BLE001 - 非法或损坏 PDF
        raise FileAccessError(f"无法解析 PDF 文件：{type(exc).__name__}") from exc

    texts: list[str] = []
    empty_pages = 0
    extracted_pages = min(page_count, max_pages)
    for index in range(extracted_pages):
        try:
            page_text = reader.pages[index].extract_text() or ""
        except Exception:  # noqa: BLE001 - 单页失败不影响其他页
            page_text = ""
        if page_text.strip():
            texts.append(page_text.strip())
        else:
            empty_pages += 1

    content = "\n\n".join(texts)
    truncated = len(content) > max_chars
    has_text = bool(content.strip())
    return {
        "path": relative_label(path, root),
        "page_count": page_count,
        "pages_extracted": extracted_pages,
        "empty_pages": empty_pages,
        "metadata": {
            "title": _metadata_value(reader, "/Title"),
            "author": _metadata_value(reader, "/Author"),
            "creator": _metadata_value(reader, "/Creator"),
            "created_at": _metadata_value(reader, "/CreationDate"),
        },
        "content": content[:max_chars],
        "text_chars": len(content),
        "has_text": has_text,
        "truncated": truncated,
        "note": (
            "未提取到文本，可能是扫描件或纯图片 PDF；不能据此推断文件内容为空。"
            if not has_text
            else "正文由 PDF 文本层提取；扫描件的图片文字无法识别。"
        ),
    }


def build_tool() -> ToolDefinition:
    return ToolDefinition(
        name="pdf_reader",
        description=(
            "读取授权目录内 PDF 的文本与元数据（标题、作者、创建时间、页数），"
            "支持分页提取。扫描件没有文本层时会明确说明未能提取，而不是编造内容。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "授权目录内的 PDF 路径"},
                "max_pages": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 60,
                    "default": 20,
                    "description": "最多解析的页数",
                },
                "max_chars": {
                    "type": "integer",
                    "minimum": 200,
                    "maximum": 20000,
                    "default": 6000,
                    "description": "返回正文的最大字符数",
                },
            },
            "required": ["path"],
            "additionalProperties": False,
        },
        handler=pdf_reader,
        timeout_seconds=30.0,
        category="file",
        risk_level="medium",
        security_level="restricted",
        max_retries=1,
        tags=["file", "pdf", "reader", "extraction"],
    )
