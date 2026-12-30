from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from backend.main import app
from src.swarm.blackboard import Blackboard
from src.swarm.models import Document

client = TestClient(app)


def test_create_and_get_session_persists_atomically(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("IRYSMIND_UPLOAD_DIR", str(tmp_path))

    create_resp = client.post("/api/v1/sessions")
    assert create_resp.status_code == 201
    created = create_resp.json()
    session_id = created["session_id"]

    assert created["uploaded_document_count"] == 0
    assert created["research_status"] == "idle"
    assert created["latest_research"] is None

    session_dir = tmp_path / session_id
    assert (session_dir / "session.json").is_file()
    assert not list(session_dir.glob("*.tmp"))

    get_resp = client.get(f"/api/v1/sessions/{session_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["session_id"] == session_id


def test_get_missing_session_returns_404(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("IRYSMIND_UPLOAD_DIR", str(tmp_path))
    resp = client.get("/api/v1/sessions/does-not-exist")
    assert resp.status_code == 404


def test_invalid_session_id_and_traversal_rejected(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("IRYSMIND_UPLOAD_DIR", str(tmp_path))
    for bad_id in ("bad id", "a/b", "..", "sess!@#"):
        resp = client.get(f"/api/v1/sessions/{bad_id}")
        assert resp.status_code in (400, 404)

    upload_resp = client.post(
        "/api/v1/documents/upload",
        data={"session_id": "../escape"},
        files=[("files", ("doc.pdf", b"%PDF-1.4", "application/pdf"))],
    )
    assert upload_resp.status_code == 400


def test_sessions_are_isolated_and_track_upload_and_research(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("IRYSMIND_UPLOAD_DIR", str(tmp_path))

    s1 = client.post("/api/v1/sessions").json()["session_id"]
    s2 = client.post("/api/v1/sessions").json()["session_id"]
    assert s1 != s2

    fake_doc = Document(id="doc_1", name="report.pdf", text="SECRET BODY TEXT", size_bytes=16)
    bb = Blackboard(task_instruction="Key risks?", iteration=2, total_tokens_used=500)

    with patch("backend.documents.ingest_file", return_value=fake_doc):
        up = client.post(
            "/api/v1/documents/upload",
            data={"session_id": s1},
            files=[("files", ("report.pdf", b"%PDF-1.4", "application/pdf"))],
        )
    assert up.status_code == 200

    with (
        patch("backend.research.ingest_file", return_value=fake_doc),
        patch("backend.research._make_caller", return_value=MagicMock()),
        patch("backend.research.run_swarm", return_value=("Final answer.", bb)),
    ):
        run = client.post(
            "/api/v1/research/run",
            json={"session_id": s1, "question": "Key risks?"},
        )
    assert run.status_code == 200

    meta1 = client.get(f"/api/v1/sessions/{s1}").json()
    meta2 = client.get(f"/api/v1/sessions/{s2}").json()

    assert meta1["uploaded_document_count"] == 1
    assert meta1["research_status"] == "completed"
    assert meta1["latest_research"]["total_tokens_used"] == 500
    assert "SECRET BODY TEXT" not in json.dumps(meta1)

    assert meta2["uploaded_document_count"] == 0
    assert meta2["research_status"] == "idle"
    assert meta2["latest_research"] is None


def test_save_and_load_session_result_and_errors(tmp_path: Path, monkeypatch) -> None:
    from backend.sessions import save_session_result

    monkeypatch.setenv("IRYSMIND_UPLOAD_DIR", str(tmp_path))
    s1 = client.post("/api/v1/sessions").json()["session_id"]
    s2 = client.post("/api/v1/sessions").json()["session_id"]

    # Missing result returns 404
    assert client.get(f"/api/v1/sessions/{s1}/result").status_code == 404
    # Invalid session ID returns 400
    assert client.get("/api/v1/sessions/bad id!/result").status_code == 400

    # Save result atomically for s1 only
    sample_result = {
        "session_id": s1,
        "status": "completed",
        "mode": "lightweight",
        "question": "Q?",
        "deliverable": "Answer",
        "findings": [],
        "evidence": [],
        "supporting_relationships": [],
        "contradicting_relationships": [],
        "disputed_entries": [],
        "unresolved_signals": [],
        "category_counts": {},
    }
    save_session_result(s1, sample_result)
    assert (tmp_path / s1 / "result.json").is_file()
    assert not list((tmp_path / s1).glob("*.tmp"))

    loaded = client.get(f"/api/v1/sessions/{s1}/result")
    assert loaded.status_code == 200
    assert loaded.json()["deliverable"] == "Answer"

    # Session isolation: s2 still has no result
    assert client.get(f"/api/v1/sessions/{s2}/result").status_code == 404

    # Malformed result.json returns clean 500
    (tmp_path / s2 / "result.json").write_text("{corrupt json", encoding="utf-8")
    corrupt_resp = client.get(f"/api/v1/sessions/{s2}/result")
    assert corrupt_resp.status_code == 500
    assert "corrupted" in corrupt_resp.json()["detail"].lower()


def test_session_run_history_order_isolation_and_retention(tmp_path: Path, monkeypatch) -> None:
    from backend.sessions import MAX_RUNS_PER_SESSION, save_session_result

    monkeypatch.setenv("IRYSMIND_UPLOAD_DIR", str(tmp_path))
    s1 = client.post("/api/v1/sessions").json()["session_id"]
    s2 = client.post("/api/v1/sessions").json()["session_id"]

    # Empty history
    assert client.get(f"/api/v1/sessions/{s1}/runs").json() == []
    assert client.get(f"/api/v1/sessions/{s1}/runs/nonexistent_run").status_code == 404
    assert client.get(f"/api/v1/sessions/{s1}/runs/bad id!").status_code == 400
    assert client.get(f"/api/v1/sessions/{s1}/runs/..%2Fsecret").status_code in (400, 404)

    # Save more than MAX_RUNS_PER_SESSION runs
    total = MAX_RUNS_PER_SESSION + 3
    run_ids = []
    for i in range(total):
        rid = save_session_result(
            s1,
            {
                "session_id": s1,
                "status": "completed",
                "mode": "lightweight",
                "question": f"Q{i}",
                "deliverable": f"Answer {i}",
                "documents_used": ["doc.pdf"],
                "entries_count": i,
                "total_tokens_used": i * 10,
            },
        )
        run_ids.append(rid)

    runs = client.get(f"/api/v1/sessions/{s1}/runs").json()
    assert len(runs) == MAX_RUNS_PER_SESSION
    # Newest-first ordering
    assert runs[0]["question"] == f"Q{total - 1}"
    assert runs[-1]["question"] == "Q3"

    # Latest result.json matches the newest run
    latest = client.get(f"/api/v1/sessions/{s1}/result").json()
    assert latest["question"] == f"Q{total - 1}"

    # Retrieve an older retained run
    older_id = runs[-1]["run_id"]
    older = client.get(f"/api/v1/sessions/{s1}/runs/{older_id}")
    assert older.status_code == 200
    assert older.json()["deliverable"] == "Answer 3"

    # Session isolation
    assert client.get(f"/api/v1/sessions/{s2}/runs").json() == []
    assert client.get(f"/api/v1/sessions/{s2}/runs/{older_id}").status_code == 404


def test_list_sessions_newest_first_skips_invalid_and_metadata_only(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("IRYSMIND_UPLOAD_DIR", str(tmp_path))

    s1 = client.post("/api/v1/sessions").json()["session_id"]
    s2 = client.post("/api/v1/sessions").json()["session_id"]

    # Make s1 older than s2
    p1 = tmp_path / s1 / "session.json"
    d1 = json.loads(p1.read_text(encoding="utf-8"))
    d1["updated_at"] = "2026-01-01T00:00:00+00:00"
    p1.write_text(json.dumps(d1), encoding="utf-8")

    # Add invalid dir name and corrupt session.json dir
    (tmp_path / "bad dir!").mkdir()
    corrupt_dir = tmp_path / "corrupt-sess"
    corrupt_dir.mkdir()
    (corrupt_dir / "session.json").write_text("{not valid json", encoding="utf-8")

    resp = client.get("/api/v1/sessions")
    assert resp.status_code == 200
    items = resp.json()
    ids = [i["session_id"] for i in items]
    assert ids == [s2, s1]
    assert "documents" not in items[0]
    assert "text" not in json.dumps(items)
