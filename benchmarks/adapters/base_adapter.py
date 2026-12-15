from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Iterable


def truncate_at_stop(text: str, stop: str | Iterable[str] | None) -> str:
    """与 MathTutorBench 官方 stop 语义一致：截取最早命中的停止串。"""
    if not text or not stop:
        return text.strip()
    stops = [stop] if isinstance(stop, str) else [item for item in stop if item]
    cut = len(text)
    for token in stops:
        index = text.find(token)
        if index >= 0:
            cut = min(cut, index)
    return text[:cut].strip()


class BaseAdapter(ABC):
    @abstractmethod
    def run_agent(
        self,
        agent_name: str,
        user_message: str,
        conversation_history: list[dict[str, Any]] | None = None,
        context: str | None = None,
        *,
        stop: str | Iterable[str] | None = None,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        """调用一个真实 EduMAIS Agent，并返回包含证据元数据的字典。"""
        raise NotImplementedError
