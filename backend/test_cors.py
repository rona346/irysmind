from __future__ import annotations

from fastapi.testclient import TestClient

from backend.config import _parse_cors_origins, get_settings
from backend.main import app

client = TestClient(app)


def test_default_cors_origins_and_wildcard_rejected(monkeypatch) -> None:
    monkeypatch.delenv("IRYSMIND_CORS_ORIGINS", raising=False)
    assert get_settings().cors_origins == (
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    )

    assert _parse_cors_origins("*, https://app.example.com/ , , *") == (
        "https://app.example.com",
    )


def test_allowed_origin_gets_cors_header_and_no_credentials() -> None:
    resp = client.get("/health", headers={"Origin": "http://localhost:5173"})
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert resp.headers.get("access-control-allow-credentials") is None


def test_disallowed_origin_gets_no_cors_header() -> None:
    resp = client.get("/health", headers={"Origin": "https://evil.example.com"})
    assert resp.status_code == 200
    assert "access-control-allow-origin" not in resp.headers


def test_preflight_options_works_without_token_but_actual_request_requires_auth(monkeypatch) -> None:
    monkeypatch.setenv("IRYSMIND_API_TOKEN", "test-token")

    preflight = client.options(
        "/api/v1/sessions",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Authorization, Content-Type",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == "http://localhost:5173"

    actual = client.post(
        "/api/v1/sessions",
        headers={"Origin": "http://localhost:5173"},
    )
    assert actual.status_code == 401
