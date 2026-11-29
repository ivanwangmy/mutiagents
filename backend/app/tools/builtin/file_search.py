from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

from app.tools.base import ToolDefinition
from app.tools.files.policy import (
    FileAccessError,
    TEXT_SUFFIXES,
    ensure_roots_enabled,
    is_hidden_or_noise,
    relative_label,
    resolve_path,
)

CONTENT_SUFFIXES = TEXT_SUFFIXES | {
    ".csv",
    ".json",
    ".yaml",
    ".yml",
    ".log",
    ".ini",
    ".conf",
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".html",
    ".xml",
}
MAX_SCANNED_FILES = 2000
MAX_CONTENT_BYTES = 2 * 1024 * 1024
MAX_SECONDS = 8.0


def _normalize_extensions(raw: Any) -> set[str] | None:
    if raw is None:
        return None
    if not isinstance(raw, list) or not raw:
        raise ValueError("extensions 必须是非空字符串数组")
    items: set[str] = set()
    for value in raw:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("extensions 中的每一项都必须是非空字符串")
        item = value.strip().lower()
        items.add(item if item.startswith(".") else f".{item}")
    return items


def _snippet(line: str, needle: str, limit: int = 160) -> str:
    text = " ".join(line.split())
    if len(text) <= limit:
        return text
    position = text.lower().find(needle)
    if position < 0:
        return text[:limit]
    start = max(0, position - limit // 3)
    return text[start : start + limit]


def _walk_files(base: Path):
    for current, dirnames, filenames in os.walk(base, followlinks=False):
        dirnames[:] = [
            name for name in dirnames if not is_hidden_or_noise(name)
        ]
        for name in filenames:
            if is_hidden_or_noise(name):
                continue
            yield Path(current) / name


async def file_search(arguments: dict[str, Any]) -> dict[str, Any]:
    query = arguments.get("query")
    if not isinstance(query, str) or not query.strip():
        raise ValueError("query 必须是非空字符串")
    query = query.strip()
    if len(query) > 200:
        raise ValueError("query 长度不能超过 200")
    max_results = arguments.get("max_results", 10)
    if isinstance(max_results, bool) or not isinstance(max_results, int):
        raise ValueError("max_results 必须是整数")
    if not 1 <= max_results <= 50:
        raise ValueError("max_results 必须在 1 到 50 之间")
    mode = arguments.get("mode", "both")
    if mode not in {"filename", "content", "both"}:
        raise ValueError("mode 必须是 filename、content 或 both")
    extensions = _normalize_extensions(arguments.get("extensions"))

    if arguments.get("path") is not None:
        base, root = resolve_path(arguments.get("path"))
        if not base.is_dir():
            raise FileAccessError("path 指向的不是目录")
        bases = [(base, root)]
    else:
        bases = [(root, root) for root in ensure_roots_enabled()]

    needle = query.lower()
    matches: list[dict[str, Any]] = []
    scanned = 0
    truncated = False
    deadline = time.monotonic() + MAX_SECONDS
    for base, root in bases:
        if not base.exists() or not base.is_dir():
            continue
        for path in _walk_files(base):
            if scanned >= MAX_SCANNED_FILES or time.monotonic() > deadline:
                truncated = True
                break
            suffix = path.suffix.lower()
            if extensions is not None and suffix not in extensions:
                continue
            scanned += 1
            relative = relative_label(path, root)

            if mode in {"filename", "both"} and needle in path.name.lower():
                matches.append(
                    {
                        "path": relative,
                        "match_type": "filename",
                        "line": None,
                        "snippet": path.name,
                        "size_bytes": path.stat().st_size,
                    }
                )
            if len(matches) >= max_results:
                break
            if mode not in {"content", "both"} or suffix not in CONTENT_SUFFIXES:
                continue
            try:
                if path.stat().st_size > MAX_CONTENT_BYTES:
                    continue
                text = path.read_bytes().decode("utf-8", errors="ignore")
            except OSError:
                continue
            for number, line in enumerate(text.splitlines(), start=1):
                if needle in line.lower():
                    matches.append(
                        {
                            "path": relative,
                            "match_type": "content",
                            "line": number,
                            "snippet": _snippet(line, needle),
                            "size_bytes": path.stat().st_size,
                        }
                    )
                    break
            if len(matches) >= max_results:
                break
        if len(matches) >= max_results or truncated:
            break

    return {
        "query": query,
        "mode": mode,
        "roots": [str(base) for base, _ in bases],
        "searched_files": scanned,
        "count": len(matches),
        "results": matches[:max_results],
        "truncated": truncated or len(matches) > max_results,
        "no_results": not matches,
        "note": (
            "仅在配置的授权目录内搜索；无结果表示授权范围内没有匹配内容，"
            "不代表该内容不存在于其他位置。"
        ),
    }


def build_tool() -> ToolDefinition:
    return ToolDefinition(
        name="file_search",
        description=(
            "在用户明确授权的文件目录内按文件名或文本内容搜索，返回命中文件、"
            "行号与上下文片段。默认跳过隐藏目录与构建产物，不访问授权范围外的路径。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "搜索关键词（不区分大小写）"},
                "path": {
                    "type": "string",
                    "description": "可选的子目录（必须在授权目录内）；缺省搜索全部授权目录",
                },
                "mode": {
                    "type": "string",
                    "enum": ["filename", "content", "both"],
                    "default": "both",
                    "description": "搜索文件名、文件内容或两者",
                },
                "extensions": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "可选扩展名过滤，如 [\".md\", \".csv\"]",
                },
                "max_results": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 50,
                    "default": 10,
                    "description": "最多返回的命中条数",
                },
            },
            "required": ["query"],
            "additionalProperties": False,
        },
        handler=file_search,
        timeout_seconds=20.0,
        category="file",
        risk_level="medium",
        security_level="restricted",
        tags=["file", "search", "content", "filename"],
    )
