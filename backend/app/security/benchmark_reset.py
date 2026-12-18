"""Benchmark Reset 安全清理逻辑。

只允许删除经过两次 Guard 校验的 Benchmark 专用 SQLite 文件。函数不会接触
生产数据库；路径不在专用目录、名称不合规或环境标记缺失时立即终止。
"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.security.benchmark_guard import (
    BenchmarkGuardError,
    assert_benchmark_marker,
    validate_benchmark_database_url,
)


def _url_for(path: Path) -> str:
    return f"sqlite+aiosqlite:///{path.resolve().as_posix()}"


async def preflight_benchmark_sqlite(path: Path, marker: str) -> dict[str, str]:
    """Reset 前预检：静态 URL 校验 + 库内标记校验。"""
    target = validate_benchmark_database_url(_url_for(path), mode=True, marker=marker)
    if not path.is_file():
        raise BenchmarkGuardError(f"Benchmark 数据库文件不存在：{path}")

    engine = create_async_engine(target.url, poolclass=None)
    try:
        factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
        async with factory() as session:
            await assert_benchmark_marker(session, expected_marker=marker)
    finally:
        await engine.dispose()

    return {
        "instance": target.instance,
        "name": target.name,
        "marker": target.marker,
        "url": target.url,
    }


async def reset_benchmark_sqlite(path: Path, marker: str) -> dict[str, object]:
    """在二次安全检查后删除 Benchmark 专用数据库文件。"""
    first = await preflight_benchmark_sqlite(path, marker)
    second = await preflight_benchmark_sqlite(path, marker)
    if first["instance"] != second["instance"] or first["name"] != second["name"]:
        raise BenchmarkGuardError("两次预检的数据库实例不一致，拒绝清理")

    resolved = path.resolve()
    resolved.unlink()
    return {
        "deleted": True,
        "instance": second["instance"],
        "name": second["name"],
        "marker": second["marker"],
        "checks": 2,
    }
