from __future__ import annotations

from sqlalchemy import Boolean, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class BenchmarkEnvironment(Base, TimestampMixin):
    """Benchmark 专用环境标记。

    该表只允许出现在经过 Guard 验证的独立测试库中，用于 Reset 前的二次确认。
    """

    __tablename__ = "benchmark_environment"

    marker: Mapped[str] = mapped_column(String(64), primary_key=True)
    school_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)
