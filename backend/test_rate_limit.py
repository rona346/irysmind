from __future__ import annotations

import threading
from pathlib import Path

from fastapi.testclient import TestClient

from backend.config import get_settings
from backend.main import app
from backend.rate_limit import SlidingWindowRateLimiter, default_limiter

client = TestClient(app)


class _FakeClock:
    def __init__(self, start: float = 100.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_sliding_window_allows_blocks_isolates_and_prunes() -> None:
    clock = _FakeClock()
    limiter = SlidingWindowRateLimiter(clock=clock)

    # Below limit succeeds
    assert limiter.check("research_run", "1.1.1.1", limit=2, window_s=60) == (True, 0)
    assert limiter.check("research_run", "1.1.1.1", limit=2, window_s=60) == (True, 0)

    # Over limit returns False with valid Retry-After
    allowed, retry_after = limiter.check("research_run", "1.1.1.1", limit=2, window_s=60)
    assert allowed is False
    assert retry_after == 60

    # Separate bucket and separate IP are independent
    assert limiter.check("sessions_create", "1.1.1.1", limit=2, window_s=60) == (True, 0)
    assert limiter.check("research_run", "2.2.2.2", limit=2, window_s=60) == (True, 0)

    # After window expires, requests are pruned and allowed again
    clock.advance(61)
    assert limiter.check("research_run", "1.1.1.1", limit=2, window_s=60) == (True, 0)
    # Empty expired buckets were cleaned up
    assert limiter.bucket_count() == 1


def test_concurrent_requests_cannot_bypass_limit() -> None:
    clock = _FakeClock()
    limiter = SlidingWindowRateLimiter(clock=clock)
    results: list[bool] = []
    lock = threading.Lock()

    def worker() -> None:
        ok, _ = limiter.check("research_run", "1.1.1.1", limit=5, window_s=60)
        with lock:
            results.append(ok)

    threads = [threading.Thread(target=worker) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert results.count(True) == 5
    assert results.count(False) == 15


def test_invalid_zero_or_negative_limits_fall_back_to_defaults(monkeypatch) -> None:
    monkeypatch.setenv("IRYSMIND_RATE_LIMIT_SESSIONS", "0")
    monkeypatch.setenv("IRYSMIND_RATE_LIMIT_UPLOADS", "-5")
    monkeypatch.setenv("IRYSMIND_RATE_LIMIT_RESEARCH", "abc")
    s = get_settings()
    assert s.rate_limit_sessions_per_window == 20
    assert s.rate_limit_uploads_per_window == 15
    assert s.rate_limit_research_per_window == 6


def test_endpoint_429_retry_after_and_health_unaffected(tmp_path: Path, monkeypatch) -> None:
    default_limiter.reset()
    monkeypatch.setenv("IRYSMIND_UPLOAD_DIR", str(tmp_path))
    monkeypatch.setenv("IRYSMIND_RATE_LIMIT_SESSIONS", "1")
    monkeypatch.delenv("IRYSMIND_API_TOKEN", raising=False)

    r1 = client.post("/api/v1/sessions")
    assert r1.status_code == 201

    r2 = client.post("/api/v1/sessions")
    assert r2.status_code == 429
    assert int(r2.headers["Retry-After"]) >= 1

    # /health is never rate-limited
    assert client.get("/health").status_code == 200
    default_limiter.reset()
