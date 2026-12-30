from __future__ import annotations

import math
import threading
import time
from collections import deque
from collections.abc import Callable

from fastapi import HTTPException, Request

from backend.config import get_settings


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._buckets: dict[tuple[str, str], deque[float]] = {}

    def _prune_key(self, key: tuple[str, str], cutoff: float) -> deque[float] | None:
        q = self._buckets.get(key)
        if q is None:
            return None
        while q and q[0] <= cutoff:
            q.popleft()
        if not q:
            del self._buckets[key]
            return None
        return q

    def check(
        self,
        bucket: str,
        client_id: str,
        limit: int,
        window_s: int,
    ) -> tuple[bool, int]:
        """Record a request if allowed; return (allowed, retry_after_seconds)."""
        now = self._clock()
        cutoff = now - window_s
        key = (bucket, client_id)

        with self._lock:
            # Prune expired keys to keep memory bounded
            for existing_key in list(self._buckets.keys()):
                self._prune_key(existing_key, cutoff)

            q = self._buckets.get(key)
            if q is not None and len(q) >= limit:
                retry_after = max(1, math.ceil((q[0] + window_s) - now))
                return False, retry_after

            if q is None:
                q = deque()
                self._buckets[key] = q
            q.append(now)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()

    def bucket_count(self) -> int:
        with self._lock:
            return len(self._buckets)


default_limiter = SlidingWindowRateLimiter()


def _client_ip(request: Request) -> str:
    """Return direct client host; never trust X-Forwarded-For headers."""
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def make_rate_limit_dependency(
    bucket: str,
    limit_getter: Callable[[], int],
    window_getter: Callable[[], int] = lambda: get_settings().rate_limit_window_s,
    limiter: SlidingWindowRateLimiter = default_limiter,
) -> Callable[[Request], None]:
    def _dependency(request: Request) -> None:
        limit = limit_getter()
        window_s = window_getter()
        allowed, retry_after = limiter.check(bucket, _client_ip(request), limit, window_s)
        if not allowed:
            raise HTTPException(
                status_code=429,
                detail=f"Rate limit exceeded for {bucket}. Please retry later.",
                headers={"Retry-After": str(retry_after)},
            )

    return _dependency


rate_limit_sessions_create = make_rate_limit_dependency(
    "sessions_create",
    lambda: get_settings().rate_limit_sessions_per_window,
)
rate_limit_documents_upload = make_rate_limit_dependency(
    "documents_upload",
    lambda: get_settings().rate_limit_uploads_per_window,
)
rate_limit_research_run = make_rate_limit_dependency(
    "research_run",
    lambda: get_settings().rate_limit_research_per_window,
)
