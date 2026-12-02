"""专业资料文本提取：只保存原件中实际出现的文字与定位信息。"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass
from pathlib import Path

from app.core.config import settings
from app.services.curriculum_parser import CurriculumParseError


@dataclass(slots=True)
class ParsedMaterialSection:
    title: str
    text: str
    page_from: int | None = None
    page_to: int | None = None


_HEADING = re.compile(
    r"^(?:#{1,6}\s+|第[一二三四五六七八九十百\d]+[章节篇](?:\s|$)|\d+(?:\.\d+){0,3}\s+)"
)


def _clean(text: str) -> str:
    lines = [re.sub(r"[ \t\u3000]+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def _text_sections(text: str) -> list[ParsedMaterialSection]:
    sections: list[ParsedMaterialSection] = []
    title = "全文"
    lines: list[str] = []

    def flush() -> None:
        nonlocal lines
        body = _clean("\n".join(lines))
        if body:
            sections.append(ParsedMaterialSection(title=title, text=body))
        lines = []

    for raw in text.splitlines():
        line = raw.strip()
        if line and _HEADING.match(line):
            flush()
            title = re.sub(r"^#{1,6}\s+", "", line).strip()[:200]
            lines = [line]
        else:
            lines.append(raw)
    flush()
    return sections


def _pdf_sections(data: bytes) -> list[ParsedMaterialSection]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover
        raise CurriculumParseError("服务端缺少 PDF 解析组件") from exc
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception as exc:  # noqa: BLE001
                raise CurriculumParseError("PDF 已加密，无法解析") from exc
        sections = []
        for page_number, page in enumerate(
            reader.pages[: settings.curriculum_parse_max_pages], start=1
        ):
            text = _clean(page.extract_text() or "")
            if not text:
                continue
            first_line = text.splitlines()[0].strip()
            title = first_line[:200] if first_line else f"第 {page_number} 页"
            sections.append(
                ParsedMaterialSection(
                    title=title,
                    text=text,
                    page_from=page_number,
                    page_to=page_number,
                )
            )
        return sections
    except CurriculumParseError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise CurriculumParseError(f"PDF 文件损坏或无法解析：{exc}") from exc


def _docx_sections(data: bytes) -> list[ParsedMaterialSection]:
    try:
        from docx import Document
    except ImportError as exc:  # pragma: no cover
        raise CurriculumParseError("服务端缺少 DOCX 解析组件") from exc
    try:
        document = Document(io.BytesIO(data))
    except Exception as exc:  # noqa: BLE001
        raise CurriculumParseError(f"DOCX 文件损坏或无法解析：{exc}") from exc

    sections: list[ParsedMaterialSection] = []
    title = "全文"
    lines: list[str] = []

    def flush() -> None:
        nonlocal lines
        body = _clean("\n".join(lines))
        if body:
            sections.append(ParsedMaterialSection(title=title, text=body))
        lines = []

    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        style = (paragraph.style.name if paragraph.style else "").lower()
        if text and (style.startswith(("heading", "标题")) or _HEADING.match(text)):
            flush()
            title = text[:200]
        if text:
            lines.append(text)
    flush()
    for index, table in enumerate(document.tables, start=1):
        rows = [
            " | ".join(_clean(cell.text) for cell in row.cells)
            for row in table.rows
            if any(cell.text.strip() for cell in row.cells)
        ]
        if rows:
            sections.append(
                ParsedMaterialSection(title=f"表格 {index}", text="\n".join(rows))
            )
    return sections


def _xlsx_sections(data: bytes) -> list[ParsedMaterialSection]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:  # pragma: no cover
        raise CurriculumParseError("服务端缺少 XLSX 解析组件") from exc
    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001
        raise CurriculumParseError(f"XLSX 文件损坏或无法解析：{exc}") from exc
    sections = []
    for sheet in workbook.worksheets:
        rows = []
        for row in sheet.iter_rows(values_only=True):
            cells = ["" if value is None else str(value).strip() for value in row]
            if any(cells):
                rows.append(" | ".join(cells))
        if rows:
            sections.append(
                ParsedMaterialSection(title=sheet.title[:200], text="\n".join(rows))
            )
    return sections


def parse_material(data: bytes, filename: str) -> list[ParsedMaterialSection]:
    if not data:
        raise CurriculumParseError("上传文件为空")
    suffix = Path(filename or "").suffix.lower().lstrip(".")
    if suffix == "pdf":
        sections = _pdf_sections(data)
    elif suffix == "docx":
        sections = _docx_sections(data)
    elif suffix == "xlsx":
        sections = _xlsx_sections(data)
    elif suffix in {"txt", "md"}:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            try:
                text = data.decode("gb18030")
            except UnicodeDecodeError as exc:
                raise CurriculumParseError("文本文件不是有效的 UTF-8 或 GB18030 编码") from exc
        sections = _text_sections(text)
    else:
        raise CurriculumParseError(f"不支持的知识资料类型：{suffix or '未知'}")
    if not sections:
        raise CurriculumParseError("文件中没有可提取的文字，未创建知识内容")
    return sections


def split_chunks(text: str, *, size: int = 1200, overlap: int = 120) -> list[str]:
    """长文本分块并保留少量重叠，避免短句被切断后失去上下文。"""
    cleaned = _clean(text)
    if not cleaned:
        return []
    chunks: list[str] = []
    start = 0
    while start < len(cleaned):
        end = min(len(cleaned), start + size)
        if end < len(cleaned):
            newline = cleaned.rfind("\n", start + size // 2, end)
            if newline > start:
                end = newline
        chunk = cleaned[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(cleaned):
            break
        start = max(start + 1, end - overlap)
    return chunks
