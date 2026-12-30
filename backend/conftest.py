from __future__ import annotations

import pytest

from backend.rate_limit import default_limiter


@pytest.fixture(autouse=True)
def reset_rate_limiter() -> None:
    """Reset the in-memory rate limiter before each test for isolation."""
    default_limiter.reset()
