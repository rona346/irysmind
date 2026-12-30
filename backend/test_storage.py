from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from backend.storage import (
    CloudStorageBackend,
    LocalStorageBackend,
    StorageError,
    get_storage_backend,
)


def test_default_backend_is_local(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("IRYSMIND_STORAGE_BACKEND", raising=False)
    monkeypatch.setenv("IRYSMIND_UPLOAD_DIR", str(tmp_path))
    backend = get_storage_backend()
    assert isinstance(backend, LocalStorageBackend)


def test_cloud_mode_requires_bucket(monkeypatch) -> None:
    monkeypatch.setenv("IRYSMIND_STORAGE_BACKEND", "cloud")
    monkeypatch.delenv("IRYSMIND_GCS_BUCKET", raising=False)
    with pytest.raises(StorageError, match="IRYSMIND_GCS_BUCKET"):
        get_storage_backend()


def test_local_storage_roundtrip_and_missing(tmp_path: Path) -> None:
    store = LocalStorageBackend(tmp_path)
    meta = {"session_id": "s1", "updated_at": "2026-01-01T00:00:00+00:00"}
    store.create_session("s1", meta)

    assert store.load_session("s1") == meta
    assert store.load_session("missing") is None
    assert len(store.list_sessions()) == 1

    store.save_document("s1", "doc.pdf", b"%PDF-1.4")
    assert store.read_document("s1", "doc.pdf") == b"%PDF-1.4"
    assert store.read_document("s1", "missing.pdf") is None

    result = {"session_id": "s1", "question": "Q?", "deliverable": "Ans"}
    store.save_result("s1", "20260101T000000Z_abcd1234", result)
    assert store.load_latest_result("s1") == result
    assert store.load_run("s1", "20260101T000000Z_abcd1234") == result
    assert store.load_run("s1", "missing_run") is None
    assert len(store.list_runs("s1")) == 1


def test_cloud_storage_adapter_mocked_and_error_handling() -> None:
    mock_blob = MagicMock()
    mock_blob.exists.return_value = True
    mock_blob.download_as_bytes.return_value = b"%PDF-1.4"

    mock_bucket = MagicMock()
    mock_bucket.name = "private-irysmind-bucket"
    mock_bucket.blob.return_value = mock_blob

    mock_gcs = MagicMock()
    mock_gcs.bucket.return_value = mock_bucket

    mock_snap = MagicMock()
    mock_snap.exists = True
    mock_snap.to_dict.return_value = {"session_id": "s1", "question": "Q?"}

    mock_doc_ref = MagicMock()
    mock_doc_ref.get.return_value = mock_snap
    mock_doc_ref.collection.return_value.document.return_value.get.return_value = mock_snap
    mock_doc_ref.collection.return_value.stream.return_value = [mock_snap]

    mock_collection = MagicMock()
    mock_collection.document.return_value = mock_doc_ref
    mock_collection.stream.return_value = [mock_snap]

    mock_firestore = MagicMock()
    mock_firestore.collection.return_value = mock_collection

    store = CloudStorageBackend(
        bucket_name="private-irysmind-bucket",
        gcs_client=mock_gcs,
        firestore_client=mock_firestore,
    )

    store.create_session("s1", {"session_id": "s1"})
    assert store.load_session("s1") == {"session_id": "s1", "question": "Q?"}
    uri = store.save_document("s1", "doc.pdf", b"%PDF-1.4")
    assert uri == "gs://private-irysmind-bucket/sessions/s1/documents/doc.pdf"
    assert store.read_document("s1", "doc.pdf") == b"%PDF-1.4"

    store.save_result("s1", "r1", {"deliverable": "ok"})
    assert store.load_latest_result("s1") is not None
    assert store.load_run("s1", "r1") is not None
    assert len(store.list_runs("s1")) == 1
    assert len(store.list_sessions()) == 1

    # Storage failure raises clean StorageError
    mock_blob.upload_from_string.side_effect = RuntimeError("GCS unavailable")
    with pytest.raises(StorageError, match="Failed to upload document to GCS"):
        store.save_document("s1", "doc.pdf", b"%PDF-1.4")


def test_cloud_mode_api_uses_storage_backend_and_returns_503_on_error(monkeypatch) -> None:
    from unittest.mock import patch
    from fastapi.testclient import TestClient
    from backend.main import app

    monkeypatch.setenv("IRYSMIND_STORAGE_BACKEND", "cloud")
    monkeypatch.delenv("IRYSMIND_API_TOKEN", raising=False)

    mock_store = MagicMock()
    mock_store.list_sessions.return_value = [
        {
            "session_id": "cloud-s1",
            "created_at": "2026-01-01T00:00:00+00:00",
            "updated_at": "2026-01-01T00:00:00+00:00",
            "uploaded_document_count": 1,
            "research_status": "idle",
            "latest_research": None,
        }
    ]
    client = TestClient(app)

    with patch("backend.sessions.get_storage_backend", return_value=mock_store):
        resp = client.get("/api/v1/sessions")
    assert resp.status_code == 200
    assert resp.json()[0]["session_id"] == "cloud-s1"

    # Cloud failure must return 503 and NEVER silently fall back to local disk
    mock_store.list_sessions.side_effect = StorageError("Firestore unavailable")
    with patch("backend.sessions.get_storage_backend", return_value=mock_store):
        err_resp = client.get("/api/v1/sessions")
    assert err_resp.status_code == 503


def test_cloud_mode_results_runs_and_upload_integration(monkeypatch) -> None:
    from unittest.mock import patch
    from fastapi.testclient import TestClient
    from backend.main import app
    from backend.sessions import save_session_result

    monkeypatch.setenv("IRYSMIND_STORAGE_BACKEND", "cloud")
    monkeypatch.delenv("IRYSMIND_API_TOKEN", raising=False)

    mock_store = MagicMock()
    mock_store.create_session.return_value = {"session_id": "cloud-s1", "documents": []}
    mock_store.load_latest_result.return_value = {"session_id": "cloud-s1", "deliverable": "OK"}
    mock_store.list_runs.return_value = [
        {"run_id": "20260101T000000Z_abcd1234", "session_id": "cloud-s1", "question": "Q?"}
    ]
    mock_store.load_run.return_value = {"run_id": "20260101T000000Z_abcd1234", "deliverable": "Run OK"}
    mock_store.load_session.return_value = {"session_id": "cloud-s1", "documents": []}

    client = TestClient(app)

    with patch("backend.sessions.get_storage_backend", return_value=mock_store):
        rid = save_session_result("cloud-s1", {"deliverable": "OK"})
        assert rid
        assert client.get("/api/v1/sessions/cloud-s1/result").status_code == 200
        assert len(client.get("/api/v1/sessions/cloud-s1/runs").json()) == 1
        assert client.get("/api/v1/sessions/cloud-s1/runs/20260101T000000Z_abcd1234").status_code == 200

        mock_store.load_latest_result.return_value = None
        assert client.get("/api/v1/sessions/cloud-s1/result").status_code == 404

        mock_store.load_run.side_effect = StorageError("Firestore down")
        assert client.get("/api/v1/sessions/cloud-s1/runs/20260101T000000Z_abcd1234").status_code == 503

    # Cloud upload failure returns 503
    mock_store.save_document.side_effect = StorageError("GCS down")
    with (
        patch("backend.sessions.get_storage_backend", return_value=mock_store),
        patch("backend.documents.get_storage_backend", return_value=mock_store),
    ):
        up = client.post(
            "/api/v1/documents/upload",
            data={"session_id": "cloud-s1"},
            files=[("files", ("a.pdf", b"%PDF-1.4", "application/pdf"))],
        )
    assert up.status_code == 503


def test_cloud_mode_research_fetches_docs_and_handles_missing_and_errors(monkeypatch) -> None:
    import json
    from unittest.mock import patch
    from fastapi.testclient import TestClient
    from backend.main import app
    from src.swarm.models import Document

    monkeypatch.setenv("IRYSMIND_STORAGE_BACKEND", "cloud")
    monkeypatch.delenv("IRYSMIND_API_TOKEN", raising=False)

    mock_store = MagicMock()
    mock_store.load_session.return_value = {
        "session_id": "cloud-r1",
        "documents": [
            {
                "document_id": "d1",
                "filename": "report.pdf",
                "stored_name": "abc_report.pdf",
                "ingestion_status": "ingested",
            }
        ],
    }
    mock_store.read_document.return_value = b"%PDF-1.4 content"

    mock_caller = MagicMock()
    mock_caller.complete.return_value = MagicMock(
        text=json.dumps({"deliverable": "Cloud summary", "findings": []}),
        tokens_total=42,
    )

    client = TestClient(app)
    with (
        patch("backend.sessions.get_storage_backend", return_value=mock_store),
        patch("backend.research.get_storage_backend", return_value=mock_store),
        patch("backend.research.ingest_file", return_value=Document(id="d1", name="abc_report.pdf", text="Q4 12%")),
        patch("backend.research._make_caller", return_value=mock_caller),
    ):
        resp = client.post(
            "/api/v1/research/run",
            json={"session_id": "cloud-r1", "question": "Summary?", "mode": "lightweight"},
        )
    assert resp.status_code == 200
    assert resp.json()["deliverable"] == "Cloud summary"
    mock_store.read_document.assert_called_with("cloud-r1", "abc_report.pdf", owner_id=None)

    # Missing document in GCS -> 404
    mock_store.read_document.return_value = None
    with (
        patch("backend.sessions.get_storage_backend", return_value=mock_store),
        patch("backend.research.get_storage_backend", return_value=mock_store),
    ):
        missing = client.post(
            "/api/v1/research/run",
            json={"session_id": "cloud-r1", "question": "Summary?", "mode": "lightweight"},
        )
    assert missing.status_code == 404

    # GCS read failure -> 503
    mock_store.read_document.side_effect = StorageError("GCS down")
    with (
        patch("backend.sessions.get_storage_backend", return_value=mock_store),
        patch("backend.research.get_storage_backend", return_value=mock_store),
    ):
        err = client.post(
            "/api/v1/research/run",
            json={"session_id": "cloud-r1", "question": "Summary?", "mode": "lightweight"},
        )
    assert err.status_code == 503


def test_cloud_record_uploaded_documents_and_status_use_save_session(monkeypatch) -> None:
    from unittest.mock import patch
    from fastapi import HTTPException
    from backend.sessions import record_research_status, record_uploaded_documents

    monkeypatch.setenv("IRYSMIND_STORAGE_BACKEND", "cloud")

    mock_store = MagicMock()
    mock_store.load_session.return_value = {
        "session_id": "cloud-meta-1",
        "owner_id": "uid-alice",
        "documents": [],
        "uploaded_document_count": 0,
        "research_status": "idle",
        "latest_research": None,
    }

    with patch("backend.sessions.get_storage_backend", return_value=mock_store):
        updated = record_uploaded_documents(
            "cloud-meta-1",
            [{"document_id": "d1", "filename": "a.pdf", "stored_name": "x_a.pdf", "file_type": "pdf", "extracted_text_length": 10, "ingestion_status": "ingested"}],
        )
        assert updated["uploaded_document_count"] == 1
        assert mock_store.save_session.call_count == 1
        saved_id, saved_meta = mock_store.save_session.call_args.args
        assert saved_id == "cloud-meta-1"
        assert saved_meta["documents"][0]["stored_name"] == "x_a.pdf"

        record_research_status("cloud-meta-1", "completed", {"question": "Test?"})
        assert mock_store.save_session.call_count == 2

        mock_store.save_session.side_effect = StorageError("Firestore unavailable")
        with pytest.raises(HTTPException) as exc1:
            record_uploaded_documents("cloud-meta-1", [])
        assert exc1.value.status_code == 503

        with pytest.raises(HTTPException) as exc2:
            record_research_status("cloud-meta-1", "failed")
        assert exc2.value.status_code == 503
