from __future__ import annotations

import secrets
import threading
from dataclasses import dataclass
from typing import Any

from fastapi import Header, HTTPException

from backend.config import get_settings

_firebase_lock = threading.Lock()
_firebase_app: Any = None


@dataclass(frozen=True)
class AuthenticatedUser:
    """Verified caller identity extracted from auth middleware."""

    uid: str
    email: str | None = None
    auth_mode: str = "disabled"


def _extract_bearer_token(authorization: str | None) -> str:
    if not authorization:
        raise HTTPException(
            status_code=401,
            detail="Missing Authorization header.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    scheme, _, token = authorization.partition(" ")
    cleaned = token.strip()
    if scheme.lower() != "bearer" or not cleaned or " " in cleaned:
        raise HTTPException(
            status_code=401,
            detail="Invalid Authorization header format. Expected 'Bearer <token>'.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return cleaned


def _get_firebase_auth(project_id: str | None = None) -> Any:
    """Lazily initialize Firebase Admin using Application Default Credentials."""
    global _firebase_app
    try:
        import firebase_admin
        from firebase_admin import auth as fb_auth
        from firebase_admin import credentials
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Firebase authentication SDK is unavailable.",
        ) from exc

    with _firebase_lock:
        if _firebase_app is None:
            try:
                if firebase_admin._apps:
                    _firebase_app = firebase_admin.get_app()
                else:
                    options = {"projectId": project_id} if project_id else None
                    _firebase_app = firebase_admin.initialize_app(
                        credentials.ApplicationDefault(),
                        options=options,
                    )
            except Exception as exc:
                raise HTTPException(
                    status_code=503,
                    detail="Firebase authentication failed to initialize.",
                ) from exc
    return fb_auth


def verify_firebase_id_token(token: str, project_id: str | None = None) -> AuthenticatedUser:
    """Verify a Firebase ID token and return the authenticated user identity."""
    fb_auth = _get_firebase_auth(project_id=project_id)
    try:
        decoded = fb_auth.verify_id_token(token, check_revoked=True)
    except HTTPException:
        raise
    except Exception as exc:
        exc_name = type(exc).__name__.lower()
        if "expired" in exc_name:
            detail = "Firebase ID token has expired."
        elif "revoked" in exc_name:
            detail = "Firebase ID token has been revoked."
        else:
            detail = "Invalid Firebase ID token."
        raise HTTPException(
            status_code=401,
            detail=detail,
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    uid = str((decoded or {}).get("uid") or "").strip()
    if not uid:
        raise HTTPException(
            status_code=401,
            detail="Firebase ID token missing verified uid.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    email_raw = (decoded or {}).get("email")
    email = str(email_raw) if email_raw else None
    return AuthenticatedUser(uid=uid, email=email, auth_mode="firebase")


def require_auth(
    authorization: str | None = Header(default=None),
) -> AuthenticatedUser:
    """Enforce configured auth mode (`disabled` for local dev, or `firebase`)."""
    settings = get_settings()
    mode = settings.auth_mode

    if mode == "firebase":
        # Never fall back to shared API token when Firebase mode is active.
        token = _extract_bearer_token(authorization)
        return verify_firebase_id_token(
            token,
            project_id=settings.firebase_project_id or None,
        )

    if mode != "disabled":
        raise HTTPException(
            status_code=503,
            detail="Unsupported authentication mode configured.",
        )

    if settings.environment.strip().lower() == "production":
        raise HTTPException(
            status_code=503,
            detail="Disabled authentication mode is not permitted in production.",
        )

    # Local dev mode: preserve optional shared API token check if configured.
    expected = settings.api_token
    if expected:
        token = _extract_bearer_token(authorization)
        if not secrets.compare_digest(token, expected):
            raise HTTPException(
                status_code=401,
                detail="Invalid API token.",
                headers={"WWW-Authenticate": "Bearer"},
            )
    return AuthenticatedUser(uid="local-dev", email=None, auth_mode="disabled")


# Backwards-compatible alias used by existing routers.
require_api_token = require_auth
