from __future__ import annotations

import time
from collections import defaultdict, deque
from threading import Lock

from app.core.config import settings


class FailureLimiter:
    """进程内登录失败限流：仅做基础保护，多实例部署时需替换为共享存储。"""

    def __init__(self, max_failures: int, window_seconds: int) -> None:
        self._max_failures = max_failures
        self._window = window_seconds
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def _prune(self, key: str, now: float) -> deque[float]:
        bucket = self._events[key]
        while bucket and now - bucket[0] > self._window:
            bucket.popleft()
        return bucket

    def is_locked(self, key: str) -> bool:
        with self._lock:
            now = time.monotonic()
            bucket = self._prune(key, now)
            return len(bucket) >= self._max_failures

    def record_failure(self, key: str) -> None:
        with self._lock:
            now = time.monotonic()
            self._prune(key, now).append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._events.pop(key, None)


login_limiter = FailureLimiter(settings.login_max_failures, settings.login_lock_seconds)
# 邀请码暴力尝试保护：同一用户 10 分钟内最多 10 次失败
join_limiter = FailureLimiter(10, 600)
