from __future__ import annotations

from pathlib import Path
from typing import Any

from app.core.config import BACKEND_DIR, settings
from app.core.logging import get_logger

logger = get_logger(__name__)

TEXT_SUFFIXES = {".txt", ".md", ".markdown"}


class FileAccessError(ValueError):
    """文件越权、路径非法或文件不可用。

    继承 ValueError，让 ToolExecutor 归类为 validation 错误且不消耗调用配额。
    """


def _resolve_setting_path(raw: str) -> Path:
    path = Path(raw)
    if not path.is_absolute():
        path = BACKEND_DIR / path
    return path.resolve()


def access_roots() -> list[Path]:
    """读取配置的授权根目录；留空表示文件工具完全禁用。"""
    roots: list[Path] = []
    for item in settings.file_access_roots.split(","):
        cleaned = item.strip().strip("\"'")
        if not cleaned:
            continue
        roots.append(_resolve_setting_path(cleaned))
    return roots


def ensure_roots_enabled() -> list[Path]:
    roots = access_roots()
    if not roots:
        raise FileAccessError(
            "未配置文件访问授权目录（FILE_ACCESS_ROOTS），文件工具已禁用；"
            "请让管理员先把用户文件目录加入授权范围。"
        )
    return roots


def knowledge_root() -> Path:
    raw = settings.knowledge_base_dir.strip()
    if not raw:
        raise FileAccessError("未配置知识库目录（KNOWLEDGE_BASE_DIR）")
    return _resolve_setting_path(raw)


def export_root() -> Path:
    roots = ensure_roots_enabled()
    sub = settings.file_export_subdir.strip() or "exports"
    if Path(sub).name != sub or sub in {".", ".."}:
        raise FileAccessError(f"导出子目录配置非法：{sub}")
    return (roots[0] / sub).resolve()


def describe_roots() -> str:
    roots = access_roots()
    if not roots:
        return "（未配置授权目录）"
    return "、".join(str(root) for root in roots)


def _match_root(path: Path, roots: list[Path]) -> Path | None:
    """返回包含该路径的最具体授权根；不包含则返回 None。"""
    matched: Path | None = None
    for root in roots:
        if path == root or root in path.parents:
            if matched is None or len(root.parts) > len(matched.parts):
                matched = root
    return matched


def resolve_path(raw: Any, *, must_exist: bool = True) -> tuple[Path, Path]:
    """把模型给出的路径解析为（真实绝对路径, 授权根）。

    安全规则：
    - 必须落在配置的授权根目录内，`..` 逃逸、绝对路径越权、符号链接逃逸统一拒绝；
    - 拒绝空字符与网络共享路径（UNC）；
    - 相对路径依次在授权根下解析，多根同时命中时报歧义而不是猜测。
    """
    if not isinstance(raw, str) or not raw.strip():
        raise FileAccessError("path 必须是非空字符串")
    text = raw.strip().strip("\"'")
    if not text or "\x00" in text:
        raise FileAccessError("路径为空或包含非法字符")
    if text.startswith(("\\\\", "//")):
        raise FileAccessError("不允许访问网络共享路径")

    roots = ensure_roots_enabled()
    candidate = Path(text)
    if candidate.is_absolute():
        resolved = candidate.resolve()
        if _match_root(resolved, roots) is None:
            raise FileAccessError(
                f"路径不在授权目录内，已拒绝访问。当前授权目录：{describe_roots()}"
            )
        if must_exist and not resolved.exists():
            raise FileAccessError(f"文件不存在：{resolved.name}")
        return resolved, _match_root(resolved, roots) or roots[0]

    hits: list[tuple[Path, Path]] = []
    for root in roots:
        resolved = (root / text).resolve()
        matched = _match_root(resolved, roots)
        if matched is None:
            continue
        if must_exist and not resolved.exists():
            continue
        hits.append((resolved, matched))
    if not hits:
        raise FileAccessError(
            f"相对路径 {text} 在授权目录中不存在。当前授权目录：{describe_roots()}"
        )
    unique = {str(path) for path, _ in hits}
    if len(unique) > 1:
        raise FileAccessError(
            f"相对路径 {text} 在多个授权目录中都存在，请使用不产生歧义的路径"
        )
    return hits[0]


def ensure_readable_file(path: Path, *, suffixes: set[str] | None = None) -> Path:
    if not path.exists():
        raise FileAccessError(f"文件不存在：{path.name}")
    if not path.is_file():
        raise FileAccessError(f"目标不是普通文件：{path.name}")
    suffix = path.suffix.lower()
    if suffixes is not None and suffix not in suffixes:
        allowed = "、".join(sorted(item.lstrip(".") for item in suffixes))
        raise FileAccessError(
            f"不支持的文件类型 {suffix or '（无扩展名）'}，该工具仅支持：{allowed}"
        )
    size = path.stat().st_size
    if size <= 0:
        raise FileAccessError(f"文件为空：{path.name}")
    if size > settings.file_max_read_bytes:
        raise FileAccessError(
            f"文件过大（{size} 字节），超过上限 {settings.file_max_read_bytes} 字节，"
            "请拆分后再读取"
        )
    return path


def read_text(path: Path) -> tuple[str, str]:
    """按常见编码真实解码文本，返回（内容, 使用的编码）。"""
    raw = path.read_bytes()
    has_bom = raw.startswith(b"\xef\xbb\xbf")
    for encoding in ("utf-8-sig", "utf-8", "gb18030", "gbk", "latin-1"):
        try:
            text = raw.decode(encoding)
        except UnicodeDecodeError:
            continue
        # 无 BOM 时按 utf-8 报告，避免把编码名称与文件实际特征混为一谈
        if encoding == "utf-8-sig":
            return text, ("utf-8-sig" if has_bom else "utf-8")
        return text, encoding
    raise FileAccessError(f"无法识别文件编码：{path.name}")


def relative_label(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.name


def is_hidden_or_noise(part: str) -> bool:
    return (
        part.startswith(".")
        or part.startswith("~$")
        or part in {"node_modules", "__pycache__", "dist", "build"}
    )
