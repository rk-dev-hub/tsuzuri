"""プロセス内メモリの回数制限（単一プロセス前提。複数台にするなら共有ストアに置き換える）。"""

import time
from threading import Lock


class SlidingWindowLimiter:
    def __init__(self, max_events: int, window_seconds: int) -> None:
        self.max_events = max_events
        self.window_seconds = window_seconds
        self._events: dict[str, list[float]] = {}
        self._lock = Lock()

    def _recent(self, key: str, now: float) -> list[float]:
        recent = [t for t in self._events.get(key, []) if now - t < self.window_seconds]
        if recent:
            self._events[key] = recent
        else:
            self._events.pop(key, None)
        return recent

    def count(self, key: str) -> int:
        with self._lock:
            return len(self._recent(key, time.monotonic()))

    def is_blocked(self, key: str) -> bool:
        return self.count(key) >= self.max_events

    def record(self, key: str) -> None:
        with self._lock:
            now = time.monotonic()
            self._events[key] = [*self._recent(key, now), now]

    def hit(self, key: str) -> bool:
        """1 回記録し、上限内なら True。"""
        with self._lock:
            now = time.monotonic()
            recent = [*self._recent(key, now), now]
            self._events[key] = recent
            return len(recent) <= self.max_events

    def reset(self, key: str) -> None:
        with self._lock:
            self._events.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._events.clear()


login_failures = SlidingWindowLimiter(max_events=5, window_seconds=900)
mfa_failures = SlidingWindowLimiter(max_events=5, window_seconds=900)
customer_api_limiter = SlidingWindowLimiter(max_events=120, window_seconds=60)
customer_code_ip_limiter = SlidingWindowLimiter(max_events=20, window_seconds=3600)


def clear_all() -> None:
    for limiter in (login_failures, mfa_failures, customer_api_limiter, customer_code_ip_limiter):
        limiter.clear()
