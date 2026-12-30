from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.auth import AuthenticatedUser, require_auth
from backend.config import Settings
from backend.main import app
from backend.storage import CloudStorageBackend, LocalStorageBackend


def _firebase_settings(tmp_path: Path) -> Settings:
    return Settings(
        upload_dir=str(tmp_path / "uploads"),
        max_upload_bytes=15 * 1024 * 1024,
        api_token="",
        cors_origins=("http://localhost:5173",),
        environment="test",
        storage_backend="local",
        gcs_bucket="",
        firestore_collection="irysmind_sessions",
        gcp_project="",
        auth_mode="firebase",
        firebase_project_id="test-project",
    )


def _user(uid: str) -> AuthenticatedUser:
    return AuthenticatedUser(uid=uid, email=f"{uid}@example.com", auth_mode="firebase")


def test_session_isolation_across_users(tmp_path: Path) -> None:
    settings = _firebase_settings(tmp_path)
    user_a = _user("uid-alice")
    user_b = _user("uid-bob")
    client = TestClient(app)

    try:
        with patch("backend.sessions.get_settings", return_value=settings):
            # User A creates a session
            app.dependency_overrides[require_auth] = lambda: user_a
            create_resp = client.post("/api/v1/sessions")
            assert create_resp.status_code == 201
            session_a = create_resp.json()
            sid_a = session_a["session_id"]
            assert session_a["owner_id"] == "uid-alice"

            # User A can retrieve and list their own session
            assert client.get(f"/api/v1/sessions/{sid_a}").status_code == 200
            list_a = client.get("/api/v1/sessions").json()
            assert [s["session_id"] for s in list_a] == [sid_a]

            # User B cannot access User A's session, result, or runs (all 404)
            app.dependency_overrides[require_auth] = lambda: user_b
            assert client.get(f"/api/v1/sessions/{sid_a}").status_code == 404
            assert client.get(f"/api/v1/sessions/{sid_a}/result").status_code == 404
            assert client.get(f"/api/v1/sessions/{sid_a}/runs").status_code == 404
            assert client.get(f"/api/v1/sessions/{sid_a}/runs/nonexistent").status_code == 404
            assert client.get("/api/v1/sessions").json() == []
    finally:
        app.dependency_overrides.clear()


def test_ownerless_legacy_session_hidden_in_firebase_mode(tmp_path: Path) -> None:
    settings = _firebase_settings(tmp_path)
    legacy_dir = tmp_path / "uploads" / "legacy123456"
    legacy_dir.mkdir(parents=True)
    (legacy_dir / "session.json").write_text(
        json.dumps(
            {
                "session_id": "legacy123456",
                "created_at": "2026-01-01T00:00:00+00:00",
                "updated_at": "2026-01-01T00:00:00+00:00",
                "uploaded_document_count": 0,
                "documents": [],
                "research_status": "idle",
                "latest_research": None,
            }
        ),
        encoding="utf-8",
    )

    client = TestClient(app)
    try:
        with patch("backend.sessions.get_settings", return_value=settings):
            app.dependency_overrides[require_auth] = lambda: _user("uid-alice")
            assert client.get("/api/v1/sessions/legacy123456").status_code == 404
            assert client.get("/api/v1/sessions").json() == []
    finally:
        app.dependency_overrides.clear()


def test_document_upload_cross_user_rejected_with_404(tmp_path: Path) -> None:
    settings = _firebase_settings(tmp_path)
    user_a = _user("uid-alice")
    user_b = _user("uid-bob")
    client = TestClient(app)

    try:
        with (
            patch("backend.sessions.get_settings", return_value=settings),
            patch("backend.documents.get_settings", return_value=settings),
        ):
            app.dependency_overrides[require_auth] = lambda: user_a
            sid_a = client.post("/api/v1/sessions").json()["session_id"]

            app.dependency_overrides[require_auth] = lambda: user_b
            resp = client.post(
                "/api/v1/documents/upload",
                data={"session_id": sid_a},
                files=[("files", ("secret.pdf", b"%PDF-1.4\nfake", "application/pdf"))],
            )
            assert resp.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_local_storage_list_sessions_filters_by_owner(tmp_path: Path) -> None:
    store = LocalStorageBackend(tmp_path / "uploads")
    store.create_session("s1", {"session_id": "s1", "owner_id": "u1", "updated_at": "2"})
    store.create_session("s2", {"session_id": "s2", "owner_id": "u2", "updated_at": "3"})
    store.create_session("s3", {"session_id": "s3", "updated_at": "1"})

    assert [s["session_id"] for s in store.list_sessions(owner_id="u1")] == ["s1"]
    assert [s["session_id"] for s in store.list_sessions(owner_id="u2")] == ["s2"]
    assert len(store.list_sessions()) == 3


def test_cloud_storage_uses_owner_scoped_blob_path() -> None:
    backend = CloudStorageBackend.__new__(CloudStorageBackend)
    assert (
        backend._blob_path("sess1", "doc.pdf", owner_id="uid-alice")
        == "users/uid-alice/sessions/sess1/documents/doc.pdf"
    )
    assert backend._blob_path("sess1", "doc.pdf") == "sessions/sess1/documents/doc.pdf"


def test_cross_user_research_run_and_cancel_rejected_with_404(tmp_path: Path) -> None:
    settings = _firebase_settings(tmp_path)
    user_a = _user("uid-alice")
    user_b = _user("uid-bob")
    client = TestClient(app)

    try:
        with (
            patch("backend.sessions.get_settings", return_value=settings),
            patch("backend.research.get_settings", return_value=settings),
        ):
            app.dependency_overrides[require_auth] = lambda: user_a
            sid_a = client.post("/api/v1/sessions").json()["session_id"]

            # User B cannot run research against User A's session
            app.dependency_overrides[require_auth] = lambda: user_b
            run_resp = client.post(
                "/api/v1/research/run",
                json={"session_id": sid_a, "question": "Leak check", "mode": "lightweight"},
            )
            assert run_resp.status_code == 404

            # User B cannot cancel User A's session
            cancel_resp = client.post(
                "/api/v1/research/cancel",
                json={"session_id": sid_a},
            )
            assert cancel_resp.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_cloud_storage_rejects_path_traversal_segments() -> None:
    import pytest
    from backend.storage import StorageError

    backend = CloudStorageBackend.__new__(CloudStorageBackend)
    for bad in ("../uid-bob", "a/b", "a\\b", "..", "", "file\x00.pdf"):
        with pytest.raises(StorageError):
            backend._blob_path("sess1", bad, owner_id="uid-alice")
        with pytest.raises(StorageError):
            backend._blob_path(bad, "doc.pdf", owner_id="uid-alice")
        with pytest.raises(StorageError):
            backend._blob_path("sess1", "doc.pdf", owner_id=bad)


def test_cloud_storage_returns_private_gs_uri_not_public_url() -> None:
    from unittest.mock import MagicMock

    mock_blob = MagicMock()
    mock_bucket = MagicMock()
    mock_bucket.name = "private-irysmind-bucket"
    mock_bucket.blob.return_value = mock_blob
    mock_gcs = MagicMock()
    mock_gcs.bucket.return_value = mock_bucket
    mock_fs = MagicMock()

    store = CloudStorageBackend(
        bucket_name="private-irysmind-bucket",
        gcs_client=mock_gcs,
        firestore_client=mock_fs,
    )
    uri = store.save_document("sess1", "doc.pdf", b"%PDF-1.4", owner_id="uid-alice")
    assert uri == "gs://private-irysmind-bucket/users/uid-alice/sessions/sess1/documents/doc.pdf"
    assert not uri.startswith("http")
    mock_blob.make_public.assert_not_called()
    mock_blob.generate_signed_url.assert_not_called()


def test_cloud_storage_firestore_list_uses_owner_where_clause() -> None:
    from unittest.mock import MagicMock

    mock_query = MagicMock()
    mock_query.stream.return_value = []
    mock_collection = MagicMock()
    mock_collection.where.return_value = mock_query
    mock_fs = MagicMock()
    mock_fs.collection.return_value = mock_collection

    store = CloudStorageBackend(
        bucket_name="private-irysmind-bucket",
        gcs_client=MagicMock(),
        firestore_client=mock_fs,
    )
    assert store.list_sessions(owner_id="uid-alice") == []
    mock_collection.where.assert_called_once_with("owner_id", "==", "uid-alice")
    mock_collection.stream.assert_not_called()


