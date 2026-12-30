from __future__ import annotations

import secrets

from fastapi import Header, HTTPException

from backend.config import get_settings


def require_api_token(authorization: str | None = Header(default=None)) -> None:
    """Enforce single-tenant Bearer token auth when IRYSMIND_API_TOKEN is set.

    When unset or empty, requests are allowed for localhost development and tests.
    """
    expected = get_settings().api_token
    if not expected:
        return

    if not authorization:
        raise HTTPException(
            status_code=401,
            detail="Missing Authorization header.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token or " " in token.strip():
        raise HTTPException(
            status_code=401,
            detail="Invalid Authorization header format. Expected 'Bearer <token>'.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not secrets.compare_digest(token.strip(), expected):
        raise HTTPException(
            status_code=401,
            detail="Invalid API token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
