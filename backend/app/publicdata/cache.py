"""공개 데이터 호출 캐시와 호출 제한.

- TTLCache: 프로세스 메모리 TTL 캐시 (최대 항목 수 제한, 만료 항목 회수)
- RateLimiter: 소스별 분당 호출 수 제한 (슬라이딩 60초 창)

세션(사용자)과 무관한 공용 자원이다. 사용자별 데이터는 캐시에 넣지 않는다 (공개 데이터 요청만 캐시).
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable
from typing import Any


class TTLCache:
    def __init__(self, max_entries: int = 256) -> None:
        self.max_entries = max_entries
        self._data: dict[str, tuple[float, Any]] = {}
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    def get(self, key: str) -> Any | None:
        with self._lock:
            hit = self._data.get(key)
            if hit is None:
                self.misses += 1
                return None
            expires, value = hit
            if time.monotonic() >= expires:
                self._data.pop(key, None)
                self.misses += 1
                return None
            self.hits += 1
            return value

    def set(self, key: str, value: Any, ttl_s: float) -> None:
        if ttl_s <= 0:
            return
        with self._lock:
            if key not in self._data and len(self._data) >= self.max_entries:
                oldest = min(self._data, key=lambda k: self._data[k][0])
                self._data.pop(oldest, None)
            self._data[key] = (time.monotonic() + float(ttl_s), value)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
            self.hits = 0
            self.misses = 0

    def stats(self) -> dict[str, int]:
        with self._lock:
            now = time.monotonic()
            live = sum(1 for expires, _v in self._data.values() if expires > now)
            return {"entries": live, "hits": self.hits, "misses": self.misses}


class RateLimiter:
    """소스별 분당 호출 제한. 허용하면 (True, 0), 넘으면 (False, 남은 초)."""

    def __init__(self, window_s: float = 60.0, clock: Callable[[], float] = time.monotonic) -> None:
        self.window_s = window_s
        self.clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int) -> tuple[bool, int]:
        if limit <= 0:
            return True, 0
        now = self.clock()
        with self._lock:
            q = self._hits.setdefault(key, deque())
            while q and now - q[0] >= self.window_s:
                q.popleft()
            if len(q) >= limit:
                retry_after = max(1, int(self.window_s - (now - q[0])) + 1)
                return False, retry_after
            q.append(now)
            return True, 0

    def clear(self) -> None:
        with self._lock:
            self._hits.clear()


CACHE = TTLCache()
LIMITER = RateLimiter()
