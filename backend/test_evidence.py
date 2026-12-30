from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from backend.evidence import extract_research_evidence
from backend.main import app
from src.swarm.blackboard import Blackboard
from src.swarm.models import Document, Entry, EntrySource, Signal

client = TestClient(app)


def _sample_blackboard() -> Blackboard:
    return Blackboard(
        task_instruction="Analyze risks",
        entries=[
            Entry(
                id="e1",
                type="observation",
                content="Revenue grew 12% YoY.",
                source=EntrySource(document="q4.pdf", section="Highlights", evidence="p. 2"),
                confidence=0.95,
                verified=True,
                status="active",
            ),
            Entry(
                id="e2",
                type="observation",
                content="Revenue grew 5% YoY.",
                source=EntrySource(document="draft.docx", section="Summary", evidence="para 1"),
                confidence=0.6,
                verified=False,
                status="disputed",
                contradicts_entries=["e1"],
            ),
            Entry(
                id="e3",
                type="analysis",
                content="Growth may be slowing.",
                source=EntrySource(document="q4.pdf", section="MD&A", evidence="p. 8"),
                confidence=0.7,
                verified=None,
                status="active",
                supports_entries=["e1"],
            ),
            Entry(
                id="e4",
                type="strategy",
                content="Check audited 10-K next.",
                confidence=0.5,
                verified=None,
                status="active",
            ),
            Entry(
                id="e5",
                type="gap",
                content="Missing FY2025 segment breakdown.",
                confidence=0.5,
                verified=None,
                status="active",
            ),
        ],
        signals=[
            Signal(
                id="s1",
                type="contradiction",
                content="Revenue growth conflict between q4.pdf and draft.docx",
                origin_entry="e2",
                priority="critical",
                status="open",
                iteration_created=1,
            ),
            Signal(
                id="s2",
                type="question",
                content="Resolved question",
                status="resolved",
            ),
        ],
    )


def test_extract_evidence_categories_provenance_and_contradictions() -> None:
    data = extract_research_evidence(_sample_blackboard())

    assert len(data["findings"]) == 5
    by_id = {f["id"]: f for f in data["findings"]}
    assert by_id["e1"]["category"] == "verified_evidence"
    assert by_id["e1"]["source"] == {"document": "q4.pdf", "section": "Highlights", "evidence": "p. 2"}
    assert by_id["e2"]["category"] == "unverified_evidence"
    assert by_id["e3"]["category"] == "analysis"
    assert by_id["e4"]["category"] == "strategy"
    assert by_id["e5"]["category"] == "gap"

    assert [e["id"] for e in data["evidence"]] == ["e1", "e2"]
    assert data["supporting_relationships"] == [{"from_entry_id": "e3", "to_entry_id": "e1"}]
    assert data["contradicting_relationships"] == [{"from_entry_id": "e2", "to_entry_id": "e1"}]
    assert [e["id"] for e in data["disputed_entries"]] == ["e2"]
    assert [s["id"] for s in data["unresolved_signals"]] == ["s1"]
    assert data["category_counts"]["verified_evidence"] == 1
    assert data["category_counts"]["unverified_evidence"] == 1
    assert data["category_counts"]["disputed"] == 1
    assert data["category_counts"]["unresolved_signals"] == 1


def test_extract_evidence_empty_blackboard() -> None:
    data = extract_research_evidence(Blackboard())
    assert data["findings"] == []
    assert data["evidence"] == []
    assert data["supporting_relationships"] == []
    assert data["contradicting_relationships"] == []
    assert data["disputed_entries"] == []
    assert data["unresolved_signals"] == []
    assert all(v == 0 for v in data["category_counts"].values())


def test_research_endpoint_exposes_evidence_and_isolates_sessions(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("IRYSMIND_UPLOAD_DIR", str(tmp_path))
    s1 = client.post("/api/v1/sessions").json()["session_id"]
    s2 = client.post("/api/v1/sessions").json()["session_id"]

    (tmp_path / s1 / "doc1.pdf").write_bytes(b"%PDF-1.4")
    (tmp_path / s2 / "doc2.pdf").write_bytes(b"%PDF-1.4")

    bb1 = _sample_blackboard()
    bb2 = Blackboard()

    with (
        patch("backend.research.ingest_file", side_effect=lambda p: Document(id="d", name=p.name, text="SECRET TEXT")),
        patch("backend.research._make_caller", return_value=MagicMock()),
        patch("backend.research.run_swarm", side_effect=[("Answer 1", bb1), ("Answer 2", bb2)]),
    ):
        r1 = client.post("/api/v1/research/run", json={"session_id": s1, "question": "Q1"}).json()
        r2 = client.post("/api/v1/research/run", json={"session_id": s2, "question": "Q2"}).json()

    assert r1["session_id"] == s1
    assert len(r1["disputed_entries"]) == 1
    assert len(r1["unresolved_signals"]) == 1
    assert "SECRET TEXT" not in str(r1)

    assert r2["session_id"] == s2
    assert r2["findings"] == []
    assert r2["disputed_entries"] == []
    assert r2["unresolved_signals"] == []
