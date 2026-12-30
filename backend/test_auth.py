from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from backend.main import app

client = TestClient(app)


def test_health_is_always_public(monkeypatch) -> None:
    monkeypatch.setenv("IRYSMIND_API_TOKEN", "super-secret-token")
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_unset_token_allows_dev_requests(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("IRYSMIND_API_TOKEN", raising=False)
    monkeypatch.setenv("IRYSMIND_UPLOAD_DIR", str(tmp_path))

    resp = client.get("/api/v1/sessions")
    assert resp.status_code == 200


def test_configured_token_rejects_missing_malformed_and_invalid(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("IRYSMIND_API_TOKEN", "super-secret-token")
    monkeypatch.setenv("IRYSMIND_UPLOAD_DIR", str(tmp_path))

    # Missing header
    r_missing = client.get("/api/v1/sessions")
    assert r_missing.status_code == 401
    assert "super-secret-token" not in r_missing.text

    # Malformed header
    r_malformed = client.get("/api/v1/sessions", headers={"Authorization": "Basic abc"})
    assert r_malformed.status_code == 401

    # Invalid token
    r_invalid = client.get("/api/v1/sessions", headers={"Authorization": "Bearer wrong-token"})
    assert r_invalid.status_code == 401
    assert "super-secret-token" not in r_invalid.text

    # Valid token succeeds
    r_ok = client.get("/api/v1/sessions", headers={"Authorization": "Bearer super-secret-token"})
    assert r_ok.status_code == 200


def test_all_api_v1_routers_are_protected(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("IRYSMIND_API_TOKEN", "super-secret-token")
    monkeypatch.setenv("IRYSMIND_UPLOAD_DIR", str(tmp_path))

    assert client.post("/api/v1/sessions").status_code == 401
    assert client.get("/api/v1/sessions/abc").status_code == 401
    assert client.get("/api/v1/sessions/abc/result").status_code == 401
    assert client.get("/api/v1/sessions/abc/runs").status_code == 401
    assert client.get("/api/v1/sessions/abc/runs/r1").status_code == 401
    assert (
        client.post(
            "/api/v1/documents/upload",
            files=[("files", ("a.pdf", b"%PDF-1.4", "application/pdf"))],
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/research/run",
            json={"session_id": "abc", "question": "Q?"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/research/cancel",
            json={"session_id": "abc"},
        ).status_code
        == 401
    )


def test_disabled_auth_rejected_in_production(monkeypatch) -> None:
    monkeypatch.setenv("IRYSMIND_AUTH_MODE", "disabled")
    monkeypatch.setenv("IRYSMIND_ENV", "production")
    resp = client.get("/api/v1/sessions")
    assert resp.status_code == 503


def test_firebase_auth_valid_token_and_uid_extraction(monkeypatch) -> None:
    from unittest.mock import MagicMock, patch
    from backend.auth import verify_firebase_id_token

    monkeypatch.setenv("IRYSMIND_AUTH_MODE", "firebase")
    monkeypatch.setenv("IRYSMIND_API_TOKEN", "should-not-be-used-as-fallback")

    mock_fb_auth = MagicMock()
    mock_fb_auth.verify_id_token.return_value = {"uid": "user_123", "email": "u@example.com"}

    with patch("backend.auth._get_firebase_auth", return_value=mock_fb_auth):
        user = verify_firebase_id_token("fake-jwt-token")
        assert user.uid == "user_123"
        assert user.email == "u@example.com"
        assert user.auth_mode == "firebase"

        ok = client.get(
            "/api/v1/sessions",
            headers={"Authorization": "Bearer fake-jwt-token"},
        )
        assert ok.status_code == 200

        # No fallback to shared API token when Firebase mode is active
        mock_fb_auth.verify_id_token.side_effect = ValueError("invalid")
        no_fallback = client.get(
            "/api/v1/sessions",
            headers={"Authorization": "Bearer should-not-be-used-as-fallback"},
        )
        assert no_fallback.status_code == 401


def test_firebase_auth_missing_malformed_expired_revoked_and_init_fail(monkeypatch) -> None:
    from unittest.mock import MagicMock, patch
    from fastapi import HTTPException

    monkeypatch.setenv("IRYSMIND_AUTH_MODE", "firebase")

    # Missing & malformed headers
    assert client.get("/api/v1/sessions").status_code == 401
    assert client.get("/api/v1/sessions", headers={"Authorization": "Basic abc"}).status_code == 401

    class ExpiredIdTokenError(Exception):
        pass

    class RevokedIdTokenError(Exception):
        pass

    mock_fb_auth = MagicMock()
    with patch("backend.auth._get_firebase_auth", return_value=mock_fb_auth):
        mock_fb_auth.verify_id_token.side_effect = ExpiredIdTokenError("expired")
        r_exp = client.get("/api/v1/sessions", headers={"Authorization": "Bearer expired-tok"})
        assert r_exp.status_code == 401
        assert "expired" in r_exp.json()["detail"].lower()

        mock_fb_auth.verify_id_token.side_effect = RevokedIdTokenError("revoked")
        r_rev = client.get("/api/v1/sessions", headers={"Authorization": "Bearer revoked-tok"})
        assert r_rev.status_code == 401
        assert "revoked" in r_rev.json()["detail"].lower()

    # Init failure fails closed with HTTP 503
    with patch(
        "backend.auth._get_firebase_auth",
        side_effect=HTTPException(status_code=503, detail="Firebase authentication failed to initialize."),
    ):
        r_fail = client.get("/api/v1/sessions", headers={"Authorization": "Bearer any-tok"})
        assert r_fail.status_code == 503
