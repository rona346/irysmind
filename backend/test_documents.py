from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.main import app
from src.swarm.models import Document

client = TestClient(app)


def test_upload_rejects_unsupported_extension(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("IRYSMIND_UPLOAD_DIR", str(tmp_path))
    response = client.post(
        "/api/v1/documents/upload",
        files=[("files", ("notes.txt", b"hello world", "text/plain"))],
    )
    assert response.status_code == 400
    assert "Unsupported file type" in response.json()["detail"]


def test_upload_rejects_oversized_file(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("IRYSMIND_UPLOAD_DIR", str(tmp_path))
    monkeypatch.setenv("IRYSMIND_MAX_UPLOAD_BYTES", "10")
    response = client.post(
        "/api/v1/documents/upload",
        files=[("files", ("big.pdf", b"x" * 11, "application/pdf"))],
    )
    assert response.status_code == 413
    assert "exceeds the maximum allowed size" in response.json()["detail"]


def test_upload_multiple_valid_files_and_no_text_leak(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("IRYSMIND_UPLOAD_DIR", str(tmp_path))

    def fake_ingest(path: Path) -> Document:
        return Document(
            id=f"doc_{path.suffix.lstrip('.')}",
            name=path.name,
            text="SECRET FULL TEXT CONTENT",
            size_bytes=path.stat().st_size,
        )

    with patch("backend.documents.ingest_file", side_effect=fake_ingest):
        response = client.post(
            "/api/v1/documents/upload",
            data={"session_id": "sess-001"},
            files=[
                ("files", ("report.pdf", b"%PDF-1.4", "application/pdf")),
                ("files", ("memo.docx", b"PK\x03\x04", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")),
                ("files", ("sheet.xlsx", b"PK\x03\x04", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")),
            ],
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["session_id"] == "sess-001"
    assert len(payload["documents"]) == 3
    assert "SECRET FULL TEXT CONTENT" not in response.text

    for doc in payload["documents"]:
        assert doc["session_id"] == "sess-001"
        assert doc["ingestion_status"] == "ingested"
        assert doc["extracted_text_length"] == len("SECRET FULL TEXT CONTENT")
        assert doc["file_type"] in {"pdf", "docx", "xlsx"}

    stored_files = [p for p in (tmp_path / "sess-001").iterdir() if p.name != "session.json"]
    assert len(stored_files) == 3


def test_upload_avoids_filename_collisions(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("IRYSMIND_UPLOAD_DIR", str(tmp_path))

    def fake_ingest(path: Path) -> Document:
        return Document(id="doc_1", name=path.name, text="ok", size_bytes=2)

    with patch("backend.documents.ingest_file", side_effect=fake_ingest):
        response = client.post(
            "/api/v1/documents/upload",
            data={"session_id": "collision-test"},
            files=[
                ("files", ("same.pdf", b"%PDF-1.4 ab", "application/pdf")),
                ("files", ("same.pdf", b"%PDF-1.4 cd", "application/pdf")),
            ],
        )

    assert response.status_code == 200
    stored_files = [p for p in (tmp_path / "collision-test").iterdir() if p.name != "session.json"]
    assert len(stored_files) == 2


def test_upload_handles_ingestion_error_string_and_exception(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("IRYSMIND_UPLOAD_DIR", str(tmp_path))

    def fake_ingest(path: Path) -> Document:
        if "bad1" in path.name:
            return Document(id="doc_err", name=path.name, text="(error reading bad1.pdf: corrupt)")
        raise RuntimeError("boom")

    with patch("backend.documents.ingest_file", side_effect=fake_ingest):
        response = client.post(
            "/api/v1/documents/upload",
            files=[
                ("files", ("bad1.pdf", b"%PDF-1.4 corrupt", "application/pdf")),
                ("files", ("bad2.pdf", b"%PDF-1.4 corrupt", "application/pdf")),
            ],
        )

    assert response.status_code == 200
    docs = response.json()["documents"]
    assert all(d["ingestion_status"] == "failed" for d in docs)
    assert all(d["extracted_text_length"] == 0 for d in docs)
    assert "corrupt" in docs[0]["error"]
    assert "boom" in docs[1]["error"]


def test_upload_rejects_mismatched_and_empty_signatures(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("IRYSMIND_UPLOAD_DIR", str(tmp_path))

    # Renamed executable disguised as PDF
    r_exe = client.post(
        "/api/v1/documents/upload",
        files=[("files", ("fake.pdf", b"MZ\x90\x00not-a-pdf", "application/pdf"))],
    )
    assert r_exe.status_code == 400
    assert "Invalid PDF file signature" in r_exe.json()["detail"]

    # Plain text disguised as DOCX
    r_docx = client.post(
        "/api/v1/documents/upload",
        files=[("files", ("fake.docx", b"plain text", "application/octet-stream"))],
    )
    assert r_docx.status_code == 400
    assert "Invalid Office document signature" in r_docx.json()["detail"]

    # Empty XLSX
    r_empty = client.post(
        "/api/v1/documents/upload",
        files=[("files", ("empty.xlsx", b"", "application/octet-stream"))],
    )
    assert r_empty.status_code == 400
    assert "empty" in r_empty.json()["detail"].lower()
