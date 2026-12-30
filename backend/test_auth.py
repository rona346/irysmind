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
