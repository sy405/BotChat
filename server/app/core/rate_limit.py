"""轻量内存限流器（单进程 Lite 模式）。

多 Worker / Scalable 模式下应替换为 Redis 限流；本模块只保证单进程正确。
"""
from __future__ import annotations

import threading
import time
from collections import deque


class SlidingWindowLimiter:
    def __init__(self, limit: int, window_seconds: int = 60) -> None:
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        """返回 True 表示放行；False 表示超限。limit <= 0 表示不限制。"""
        if self.limit <= 0:
            return True
        now = time.monotonic()
        cutoff = now - self.window
        with self._lock:
            bucket = self._hits.setdefault(key, deque())
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= self.limit:
                return False
            bucket.append(now)
            # 防止长时间运行后字典无限增长
            if len(self._hits) > 10000:
                for k in [k for k, v in self._hits.items() if not v or v[-1] < cutoff]:
                    self._hits.pop(k, None)
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


class RateLimiters:
    """全局限流器集合。"""

    def __init__(self) -> None:
        self._instances: dict[str, SlidingWindowLimiter] = {}

    def get(self, name: str, limit: int) -> SlidingWindowLimiter:
        if name not in self._instances:
            self._instances[name] = SlidingWindowLimiter(limit)
        return self._instances[name]

    def reset(self) -> None:
        self._instances.clear()


limiters = RateLimiters()
