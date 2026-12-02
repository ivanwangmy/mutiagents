from __future__ import annotations

import hashlib
import io
import re
import stat
import zipfile
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any

from pptx import Presentation as PptxPresentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.oxml.ns import qn

PPTX_MIME = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
PRESENTATION_CONTENT_TYPE = (
    "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"
)
EMU_PER_PIXEL = 9525


class PresentationParseError(Exception):
    def __init__(self, message: str, code: str = "parse_error") -> None:
        super().__init__(message)
        self.code = code


@dataclass
class ParsedAsset:
    asset_index: int
    extension: str
    content_type: str
    content: bytes


@dataclass
class ParsedSlide:
    slide_index: int
    title: str | None
    text_content: str | None
    notes: str | None
    blocks: list[dict[str, Any]]
    width: int
    height: int
    parse_warnings: list[dict[str, Any]] = field(default_factory=list)
    assets: list[ParsedAsset] = field(default_factory=list)


@dataclass
class ParsedPresentation:
    slides: list[ParsedSlide]
    warnings: list[dict[str, Any]]


def _safe_archive_path(name: str) -> bool:
    normalized = name.replace("\\", "/")
    path = PurePosixPath(normalized)
    return not (
        normalized.startswith("/")
        or re.match(r"^[A-Za-z]:", normalized)
        or ".." in path.parts
    )


def validate_pptx_archive(
    content: bytes,
    *,
    max_entries: int = 10_000,
    max_uncompressed_bytes: int = 500 * 1024 * 1024,
) -> None:
    if content.startswith(bytes.fromhex("d0cf11e0a1b11ae1")):
        raise PresentationParseError(
            "加密或旧版二进制演示文稿不受支持，请另存为未加密的 PPTX",
            code="encrypted",
        )
    if not content.startswith(b"PK"):
        raise PresentationParseError("文件不是有效的 PPTX，或文件已加密/损坏", code="corrupt")
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            entries = archive.infolist()
            if not entries or len(entries) > max_entries:
                raise PresentationParseError("PPTX 内部文件数量异常", code="corrupt")
            total_size = 0
            for entry in entries:
                if not _safe_archive_path(entry.filename):
                    raise PresentationParseError("PPTX 包含非法内部路径", code="unsafe_archive")
                if stat.S_ISLNK(entry.external_attr >> 16):
                    raise PresentationParseError("PPTX 不允许包含符号链接", code="unsafe_archive")
                if entry.flag_bits & 0x1:
                    raise PresentationParseError("不支持加密的 PPTX 文件", code="encrypted")
                total_size += entry.file_size
                if total_size > max_uncompressed_bytes:
                    raise PresentationParseError("PPTX 解压后大小超过安全上限", code="unsafe_archive")
            names = set(archive.namelist())
            required = {"[Content_Types].xml", "_rels/.rels", "ppt/presentation.xml"}
            if not required.issubset(names):
                raise PresentationParseError("PPTX 缺少必要的文档结构", code="corrupt")
            content_types = archive.read("[Content_Types].xml")
            if b"vbaProject" in content_types or b"macroEnabled" in content_types:
                raise PresentationParseError("不支持包含宏的演示文稿", code="unsafe_archive")
            if PRESENTATION_CONTENT_TYPE.encode() not in content_types:
                raise PresentationParseError("文件内容不是标准 PPTX 演示文稿", code="corrupt")
            broken = archive.testzip()
            if broken:
                raise PresentationParseError("PPTX 内部文件校验失败", code="corrupt")
    except PresentationParseError:
        raise
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as exc:
        raise PresentationParseError("PPTX 已损坏或采用不支持的加密方式", code="corrupt") from exc


def _position(shape: Any) -> dict[str, int]:
    return {
        key: int(round(int(getattr(shape, key, 0) or 0) / EMU_PER_PIXEL))
        for key in ("left", "top", "width", "height")
    }


def _warning(shape: Any, code: str, message: str) -> dict[str, Any]:
    return {
        "code": code,
        "message": message,
        "shape_id": int(shape.shape_id),
        "shape_name": str(shape.name),
    }


def _is_bullet(paragraph: Any) -> bool:
    properties = paragraph._p.pPr
    if properties is None:
        return bool(paragraph.level)
    if properties.find(qn("a:buNone")) is not None:
        return False
    return bool(paragraph.level) or any(
        properties.find(qn(tag)) is not None
        for tag in ("a:buChar", "a:buAutoNum", "a:buBlip")
    )


def _text_block(shape: Any, *, is_title: bool) -> dict[str, Any] | None:
    paragraphs = [
        {
            "text": paragraph.text,
            "level": int(paragraph.level),
            "is_bullet": _is_bullet(paragraph),
        }
        for paragraph in shape.text_frame.paragraphs
        if paragraph.text.strip()
    ]
    if not paragraphs:
        return None
    return {
        "type": "list" if any(item["is_bullet"] for item in paragraphs) else "text",
        "role": "title" if is_title else "body",
        "shape_id": int(shape.shape_id),
        "shape_name": str(shape.name),
        "position": _position(shape),
        "text": "\n".join(item["text"] for item in paragraphs),
        "paragraphs": paragraphs,
    }


def _parse_slide(slide: Any, slide_index: int, width: int, height: int) -> ParsedSlide:
    blocks: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    assets: list[ParsedAsset] = []
    text_parts: list[str] = []
    title_shape = slide.shapes.title

    for shape in slide.shapes:
        block: dict[str, Any] | None = None
        warning: dict[str, Any] | None = None
        try:
            shape_type = shape.shape_type
            if getattr(shape, "has_table", False):
                rows = [
                    [cell.text for cell in row.cells]
                    for row in shape.table.rows
                ]
                block = {
                    "type": "table",
                    "shape_id": int(shape.shape_id),
                    "shape_name": str(shape.name),
                    "position": _position(shape),
                    "rows": rows,
                    "status": "parsed",
                }
                text_parts.extend(cell for row in rows for cell in row if cell.strip())
            elif getattr(shape, "has_chart", False):
                warning = _warning(
                    shape,
                    "chart_unsupported",
                    "已识别图表；当前版本不解析图表数据或视觉含义",
                )
                block = {
                    "type": "chart",
                    "shape_id": int(shape.shape_id),
                    "shape_name": str(shape.name),
                    "position": _position(shape),
                    "status": "unsupported",
                    "reason": warning["message"],
                }
            elif shape_type == MSO_SHAPE_TYPE.PICTURE:
                image = shape.image
                extension = re.sub(r"[^a-z0-9]", "", image.ext.lower()) or "bin"
                block = {
                    "type": "image",
                    "shape_id": int(shape.shape_id),
                    "shape_name": str(shape.name),
                    "position": _position(shape),
                    "content_type": image.content_type,
                    "size_bytes": len(image.blob),
                    "sha256": hashlib.sha256(image.blob).hexdigest(),
                    "asset_index": len(assets),
                    "status": "extracted",
                }
                assets.append(
                    ParsedAsset(
                        asset_index=len(assets),
                        extension=extension,
                        content_type=image.content_type,
                        content=image.blob,
                    )
                )
            elif shape_type in {
                MSO_SHAPE_TYPE.DIAGRAM,
                MSO_SHAPE_TYPE.MEDIA,
                MSO_SHAPE_TYPE.WEB_VIDEO,
                MSO_SHAPE_TYPE.EMBEDDED_OLE_OBJECT,
                MSO_SHAPE_TYPE.LINKED_OLE_OBJECT,
                MSO_SHAPE_TYPE.LINKED_PICTURE,
                MSO_SHAPE_TYPE.OLE_CONTROL_OBJECT,
                MSO_SHAPE_TYPE.FORM_CONTROL,
                MSO_SHAPE_TYPE.GROUP,
                MSO_SHAPE_TYPE.INK,
            }:
                labels = {
                    MSO_SHAPE_TYPE.DIAGRAM: "SmartArt/图示",
                    MSO_SHAPE_TYPE.MEDIA: "音视频",
                    MSO_SHAPE_TYPE.WEB_VIDEO: "在线视频",
                    MSO_SHAPE_TYPE.EMBEDDED_OLE_OBJECT: "OLE/公式对象",
                    MSO_SHAPE_TYPE.LINKED_OLE_OBJECT: "链接对象",
                    MSO_SHAPE_TYPE.LINKED_PICTURE: "链接图片",
                    MSO_SHAPE_TYPE.OLE_CONTROL_OBJECT: "OLE 控件",
                    MSO_SHAPE_TYPE.FORM_CONTROL: "表单控件",
                    MSO_SHAPE_TYPE.GROUP: "组合形状",
                    MSO_SHAPE_TYPE.INK: "手写墨迹",
                }
                warning = _warning(
                    shape,
                    "complex_element_unsupported",
                    f"已识别{labels[shape_type]}；当前版本仅保留位置，不解析其内部含义",
                )
                block = {
                    "type": "unsupported",
                    "shape_id": int(shape.shape_id),
                    "shape_name": str(shape.name),
                    "shape_type": str(shape_type),
                    "position": _position(shape),
                    "status": "unsupported",
                    "reason": warning["message"],
                }
            elif getattr(shape, "has_text_frame", False):
                block = _text_block(
                    shape,
                    is_title=bool(
                        title_shape is not None
                        and shape.shape_id == title_shape.shape_id
                    ),
                )
                if block:
                    text_parts.append(block["text"])

            formula_nodes = shape._element.xpath(".//m:oMath | .//m:oMathPara")
            if formula_nodes:
                formula_warning = _warning(
                    shape,
                    "formula_unsupported",
                    "已识别 Office 数学公式；当前版本不解析公式语义",
                )
                warnings.append(formula_warning)
                blocks.append(
                    {
                        "type": "formula",
                        "shape_id": int(shape.shape_id),
                        "shape_name": str(shape.name),
                        "position": _position(shape),
                        "status": "unsupported",
                        "reason": formula_warning["message"],
                    }
                )
        except (AttributeError, KeyError, ValueError, TypeError) as exc:
            warning = _warning(
                shape,
                "element_parse_failed",
                f"元素解析失败，已保留位置标记：{type(exc).__name__}",
            )
            block = {
                "type": "unsupported",
                "shape_id": int(shape.shape_id),
                "shape_name": str(shape.name),
                "position": _position(shape),
                "status": "unsupported",
                "reason": warning["message"],
            }

        if block is not None:
            blocks.append(block)
        if warning is not None:
            warnings.append(warning)

    if slide._element.find(qn("p:timing")) is not None:
        warnings.append(
            {
                "code": "animation_unsupported",
                "message": "页面包含动画或切换效果；阅读器只显示静态渲染结果",
            }
        )

    title = None
    if title_shape is not None and title_shape.text.strip():
        title = title_shape.text.strip()[:300]
    notes = None
    if slide.has_notes_slide:
        value = slide.notes_slide.notes_text_frame.text.strip()
        notes = value or None
    return ParsedSlide(
        slide_index=slide_index,
        title=title,
        text_content="\n".join(text_parts) or None,
        notes=notes,
        blocks=blocks,
        width=width,
        height=height,
        parse_warnings=warnings,
        assets=assets,
    )


def parse_pptx(
    content: bytes,
    *,
    max_slides: int = 200,
    max_uncompressed_bytes: int = 500 * 1024 * 1024,
) -> ParsedPresentation:
    validate_pptx_archive(
        content, max_uncompressed_bytes=max_uncompressed_bytes
    )
    try:
        presentation = PptxPresentation(io.BytesIO(content))
    except PresentationParseError:
        raise
    except Exception as exc:
        raise PresentationParseError("PPTX 解析失败，文件可能损坏或已加密", code="corrupt") from exc
    if not presentation.slides:
        raise PresentationParseError("PPTX 不包含任何幻灯片", code="parse_error")
    if len(presentation.slides) > max_slides:
        raise PresentationParseError(
            f"幻灯片数量超过 {max_slides} 页上限", code="too_many_slides"
        )
    width = int(round(presentation.slide_width / EMU_PER_PIXEL))
    height = int(round(presentation.slide_height / EMU_PER_PIXEL))
    slides = [
        _parse_slide(slide, index, width, height)
        for index, slide in enumerate(presentation.slides, start=1)
    ]
    warnings = [
        {"slide_index": slide.slide_index, **warning}
        for slide in slides
        for warning in slide.parse_warnings
    ]
    return ParsedPresentation(slides=slides, warnings=warnings)
