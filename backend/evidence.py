from __future__ import annotations

from typing import Any

from src.swarm.blackboard import Blackboard
from src.swarm.models import Entry, Signal

_FACTUAL_TYPES = frozenset({"observation", "calculation"})


def _categorize_entry(entry: Entry) -> str:
    """Classify an entry honestly without claiming unverified items are verified."""
    if entry.type == "gap":
        return "gap"
    if entry.type == "strategy":
        return "strategy"
    if entry.verified is True and entry.type in (_FACTUAL_TYPES | {"analysis"}):
        return "verified_evidence"
    if entry.type == "analysis":
        return "analysis"
    if entry.type in _FACTUAL_TYPES:
        return "unverified_evidence"
    return "other"


def _serialize_source(entry: Entry) -> dict[str, Any] | None:
    if entry.source is None:
        return None
    return {
        "document": entry.source.document,
        "section": entry.source.section,
        "evidence": entry.source.evidence,
    }


def _serialize_entry(entry: Entry) -> dict[str, Any]:
    return {
        "id": entry.id,
        "type": entry.type,
        "category": _categorize_entry(entry),
        "content": entry.content,
        "status": entry.status,
        "confidence": entry.confidence,
        "verified": entry.verified,
        "source": _serialize_source(entry),
        "supports_entries": list(entry.supports_entries),
        "contradicts_entries": list(entry.contradicts_entries),
        "addresses_signals": list(entry.addresses_signals),
    }


def _serialize_signal(signal: Signal) -> dict[str, Any]:
    return {
        "id": signal.id,
        "type": signal.type,
        "content": signal.content,
        "origin_entry": signal.origin_entry,
        "priority": signal.priority,
        "status": signal.status,
        "addressed_by": signal.addressed_by,
        "iteration_created": signal.iteration_created,
    }


def extract_research_evidence(blackboard: Blackboard) -> dict[str, Any]:
    """Extract structured findings, provenance, relationships, and open signals."""
    findings = [_serialize_entry(e) for e in blackboard.entries]
    evidence = [f for f in findings if f["type"] in _FACTUAL_TYPES]
    disputed_entries = [f for f in findings if f["status"] == "disputed"]

    supporting_relationships = [
        {"from_entry_id": e.id, "to_entry_id": target}
        for e in blackboard.entries
        for target in e.supports_entries
    ]
    contradicting_relationships = [
        {"from_entry_id": e.id, "to_entry_id": target}
        for e in blackboard.entries
        for target in e.contradicts_entries
    ]
    unresolved_signals = [
        _serialize_signal(s) for s in blackboard.signals if s.status == "open"
    ]

    category_counts = {
        "verified_evidence": sum(1 for f in findings if f["category"] == "verified_evidence"),
        "unverified_evidence": sum(1 for f in findings if f["category"] == "unverified_evidence"),
        "analysis": sum(1 for f in findings if f["category"] == "analysis"),
        "strategy": sum(1 for f in findings if f["category"] == "strategy"),
        "gap": sum(1 for f in findings if f["category"] == "gap"),
        "disputed": len(disputed_entries),
        "unresolved_signals": len(unresolved_signals),
    }

    return {
        "findings": findings,
        "evidence": evidence,
        "supporting_relationships": supporting_relationships,
        "contradicting_relationships": contradicting_relationships,
        "disputed_entries": disputed_entries,
        "unresolved_signals": unresolved_signals,
        "category_counts": category_counts,
    }
