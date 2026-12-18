"""Benchmark 专用数据库 Guard。

职责：在任何 Benchmark 读写/重置发生前，验证：

1. Benchmark 模式已显式启用（默认关闭）；
2. 数据库实例位于 Benchmark 专用目录/主机；
3. 数据库名称符合 Benchmark 命名约定；
4. 环境标记一致；SQLite 库还需通过 ``benchmark_environment`` 表校验。

任何无法确认的场合都立即终止，不允许连接、修改或清理生产数据库。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings


class BenchmarkGuardError(RuntimeError):
    """Benchmark 安全守卫失败。"""


class BenchmarkModeDisabled(BenchmarkGuardError):
    """Benchmark 模式未启用，所有专用操作必须拒绝。"""


class UnsafeBenchmarkDatabase(BenchmarkGuardError):
    """数据库实例、名称或环境标记无法确认为 Benchmark 专用。"""


@dataclass(frozen=True)
class BenchmarkDatabaseTarget:
    url: str
    instance: str
    name: str
    marker: str
    scheme: str


def benchmark_root() -> Path:
    return settings.benchmark_db_root_path


def validate_benchmark_database_url(
    url: str | None = None,
    *,
    mode: bool | None = None,
    marker: str | None = None,
) -> BenchmarkDatabaseTarget:
    """静态校验数据库 URL；不建立连接，不修改任何数据。"""
    enabled = settings.benchmark_eval_mode if mode is None else mode
    if not enabled:
        raise BenchmarkModeDisabled("Benchmark 专用模式未启用，拒绝执行")

    expected_marker = marker or settings.benchmark_env_marker
    raw = url or settings.database_url
    parsed = urlparse(raw)
    scheme = parsed.scheme

    if scheme in {"sqlite", "sqlite+aiosqlite"}:
        raw_path = raw.split("///", 1)[-1] if "///" in raw else parsed.path
        path = Path(raw_path)
        root = benchmark_root().resolve()
        if not path.is_absolute():
            path = (root / path).resolve()
        else:
            path = path.resolve()

        try:
            path.relative_to(root)
        except ValueError as exc:
            raise UnsafeBenchmarkDatabase(f"数据库实例不在 Benchmark 专用目录：{path}") from exc
        if path.parent != root:
            raise UnsafeBenchmarkDatabase(f"数据库文件必须直接位于 Benchmark 根目录：{path}")
        if not path.name.startswith("bench_") or not path.name.endswith(".sqlite3"):
            raise UnsafeBenchmarkDatabase(f"数据库名称不符合 Benchmark 约定：{path.name}")

        return BenchmarkDatabaseTarget(
            url=raw,
            instance=str(path),
            name=path.stem,
            marker=expected_marker,
            scheme=scheme,
        )

    if scheme in {"postgresql", "postgresql+asyncpg", "postgresql+psycopg"}:
        database_name = parsed.path.lstrip("/")
        host = parsed.hostname or ""
        port = parsed.port or 5432
        if not database_name or "bench" not in database_name.lower():
            raise UnsafeBenchmarkDatabase(f"PostgreSQL 数据库名不含 bench 标记：{database_name!r}")
        query = parse_qs(parsed.query)
        marker_values = query.get("benchmark_marker", []) + query.get("application_name", [])
        if expected_marker not in marker_values:
            raise UnsafeBenchmarkDatabase("PostgreSQL 连接未提供匹配的 benchmark_marker/application_name")

        return BenchmarkDatabaseTarget(
            url=raw,
            instance=f"{host}:{port}/{database_name}",
            name=database_name,
            marker=expected_marker,
            scheme=scheme,
        )

    raise UnsafeBenchmarkDatabase(f"不支持的数据库 scheme：{scheme!r}")


async def assert_benchmark_marker(
    db: AsyncSession, *, expected_marker: str | None = None
) -> BenchmarkDatabaseTarget:
    """二次校验：确认当前连接的数据库内存在启用的 Benchmark 标记。"""
    target = validate_benchmark_database_url(marker=expected_marker)
    marker = expected_marker or target.marker
    try:
        result = await db.execute(
            text(
                "SELECT marker FROM benchmark_environment "
                "WHERE marker = :marker AND enabled = 1"
            ),
            {"marker": marker},
        )
        row = result.first()
    except Exception as exc:  # noqa: BLE001 - 表缺失或损坏即视为不安全
        raise UnsafeBenchmarkDatabase(
            f"无法读取 benchmark_environment 标记表：{exc}"
        ) from exc
    if row is None:
        raise UnsafeBenchmarkDatabase("benchmark_environment 中不存在启用的环境标记")
    return target
