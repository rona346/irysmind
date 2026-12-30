from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from backend.auth import AuthenticatedUser, require_api_token, require_auth
from backend.config import get_settings
from backend.rate_limit import rate_limit_sessions_create
from backend.storage import StorageError, get_storage_backend

router = APIRouter(
    prefix="/api/v1/sessions",
    tags=["sessions"],
    dependencies=[Depends(require_api_token)],
)

_SAFE_SESSION_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_SAFE_RUN_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_METADATA_FILENAME = "session.json"
_RESULT_FILENAME = "result.json"
_RUNS_DIRNAME = "runs"
MAX_RUNS_PER_SESSION = 20


def _check_session_ownership(meta: dict[str, Any], user: AuthenticatedUser | None) -> None:
    """Enforce owner_id isolation in Firebase multi-user mode.

    Cross-user and ownerless legacy records fail closed with HTTP 404.
    """
    if user is None or user.auth_mode != "firebase":
        return
    owner_id = meta.get("owner_id")
    if not owner_id or owner_id != user.uid:
        raise HTTPException(status_code=404, detail="Session not found.")


def _owner_filter(user: AuthenticatedUser | None) -> str | None:
    if user is not None and user.auth_mode == "firebase":
        return user.uid
    return None


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def validate_session_id(session_id: str) -> str:
    """Validate a session ID and guard against path traversal."""
    cleaned = session_id.strip()
    if not _SAFE_SESSION_RE.match(cleaned):
        raise HTTPException(
            status_code=400,
            detail="Invalid session_id. Use 1-64 alphanumeric, hyphen, or underscore characters.",
        )
    return cleaned


def get_session_dir(session_id: str) -> Path:
    """Return the resolved directory for a session within the upload root."""
    validated = validate_session_id(session_id)
    base_dir = Path(get_settings().upload_dir).resolve()
    session_dir = (base_dir / validated).resolve()
    if not session_dir.is_relative_to(base_dir) or session_dir == base_dir:
        raise HTTPException(status_code=400, detail="Invalid session_id path.")
    return session_dir


def _metadata_path(session_id: str) -> Path:
    return get_session_dir(session_id) / _METADATA_FILENAME


def _write_json_atomic(session_dir: Path, filename: str, data: dict[str, Any]) -> None:
    session_dir.mkdir(parents=True, exist_ok=True)
    target = session_dir / filename
    tmp = session_dir / f"{filename}.{uuid.uuid4().hex}.tmp"
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, target)


def _write_metadata_atomic(session_dir: Path, data: dict[str, Any]) -> None:
    _write_json_atomic(session_dir, _METADATA_FILENAME, data)


def validate_run_id(run_id: str) -> str:
    """Validate a run ID and guard against path traversal."""
    cleaned = run_id.strip()
    if not _SAFE_RUN_ID_RE.match(cleaned):
        raise HTTPException(
            status_code=400,
            detail="Invalid run_id. Use 1-80 alphanumeric, hyphen, or underscore characters.",
        )
    return cleaned


def _get_runs_dir(session_dir: Path) -> Path:
    runs_dir = (session_dir / _RUNS_DIRNAME).resolve()
    if not runs_dir.is_relative_to(session_dir.resolve()):
        raise HTTPException(status_code=400, detail="Invalid runs directory path.")
    return runs_dir


def _prune_old_runs(runs_dir: Path, max_runs: int = MAX_RUNS_PER_SESSION) -> None:
    files = sorted(runs_dir.glob("*.json"), key=lambda p: p.name)
    if len(files) > max_runs:
        for old in files[: len(files) - max_runs]:
            try:
                old.unlink()
            except OSError:
                pass


def save_session_result(
    session_id: str,
    result: dict[str, Any],
    owner_id: str | None = None,
) -> str:
    """Persist the latest research result and an individual run file atomically."""
    validated = validate_session_id(session_id)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    run_id = f"{ts}_{uuid.uuid4().hex[:8]}"
    payload = {**result, "owner_id": owner_id} if owner_id else result
    if get_settings().storage_backend == "cloud":
        try:
            get_storage_backend().save_result(validated, run_id, payload)
        except StorageError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return run_id
    session_dir = get_session_dir(validated)
    if not session_dir.is_dir():
        raise HTTPException(status_code=404, detail=f"Session not found: {session_id}")
    _write_json_atomic(session_dir, _RESULT_FILENAME, payload)
    runs_dir = _get_runs_dir(session_dir)
    _write_json_atomic(runs_dir, f"{run_id}.json", payload)
    _prune_old_runs(runs_dir)
    return run_id


def list_session_runs(
    session_id: str,
    user: AuthenticatedUser | None = None,
) -> list[dict[str, Any]]:
    """Return newest-first summary metadata for persisted runs in a session."""
    validated = validate_session_id(session_id)
    if user is not None and user.auth_mode == "firebase":
        load_session(validated, user=user)
    if get_settings().storage_backend == "cloud":
        try:
            raw_runs = get_storage_backend().list_runs(validated)
        except StorageError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return [
            {
                "run_id": data.get("run_id", ""),
                "session_id": data.get("session_id", validated),
                "question": data.get("question", ""),
                "mode": data.get("mode", "full"),
                "status": data.get("status", "completed"),
                "documents_count": len(data.get("documents_used") or []),
                "entries_count": data.get("entries_count", len(data.get("findings") or [])),
                "total_tokens_used": data.get("total_tokens_used", 0),
                "created_at": str(data.get("run_id", "")).split("_", 1)[0],
            }
            for data in raw_runs
            if isinstance(data, dict)
        ]
    session_dir = get_session_dir(validated)
    if not session_dir.is_dir():
        raise HTTPException(status_code=404, detail=f"Session not found: {session_id}")
    runs_dir = _get_runs_dir(session_dir)
    if not runs_dir.is_dir():
        return []
    summaries: list[dict[str, Any]] = []
    for path in sorted(runs_dir.glob("*.json"), key=lambda p: p.name, reverse=True):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        summaries.append(
            {
                "run_id": path.stem,
                "session_id": data.get("session_id", session_id),
                "question": data.get("question", ""),
                "mode": data.get("mode", "full"),
                "status": data.get("status", "completed"),
                "documents_count": len(data.get("documents_used") or []),
                "entries_count": data.get("entries_count", len(data.get("findings") or [])),
                "total_tokens_used": data.get("total_tokens_used", 0),
                "created_at": path.stem.split("_", 1)[0],
            }
        )
    return summaries


def load_session_run(
    session_id: str,
    run_id: str,
    user: AuthenticatedUser | None = None,
) -> dict[str, Any]:
    """Load a specific persisted research run for a session."""
    validated = validate_session_id(session_id)
    validated_run_id = validate_run_id(run_id)
    if user is not None and user.auth_mode == "firebase":
        load_session(validated, user=user)
    if get_settings().storage_backend == "cloud":
        try:
            data = get_storage_backend().load_run(validated, validated_run_id)
        except StorageError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        if data is None:
            raise HTTPException(status_code=404, detail=f"Research run not found: {validated_run_id}")
        return data
    session_dir = get_session_dir(validated)
    if not session_dir.is_dir():
        raise HTTPException(status_code=404, detail=f"Session not found: {session_id}")
    runs_dir = _get_runs_dir(session_dir)
    run_path = (runs_dir / f"{validated_run_id}.json").resolve()
    if not run_path.is_relative_to(runs_dir):
        raise HTTPException(status_code=400, detail="Invalid run_id path.")
    if not run_path.is_file():
        raise HTTPException(status_code=404, detail=f"Research run not found: {validated_run_id}")
    try:
        data = json.loads(run_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=500,
            detail="Stored research run is corrupted or unreadable.",
        ) from exc
    if not isinstance(data, dict):
        raise HTTPException(
            status_code=500,
            detail="Stored research run has an invalid format.",
        )
    return data


def load_session_result(
    session_id: str,
    user: AuthenticatedUser | None = None,
) -> dict[str, Any]:
    """Load the latest persisted research result for a session."""
    validated = validate_session_id(session_id)
    if user is not None and user.auth_mode == "firebase":
        load_session(validated, user=user)
    if get_settings().storage_backend == "cloud":
        try:
            data = get_storage_backend().load_latest_result(validated)
        except StorageError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        if data is None:
            raise HTTPException(status_code=404, detail=f"No research result found for session: {session_id}")
        return data
    session_dir = get_session_dir(validated)
    if not session_dir.is_dir():
        raise HTTPException(status_code=404, detail=f"Session not found: {session_id}")
    result_path = session_dir / _RESULT_FILENAME
    if not result_path.is_file():
        raise HTTPException(status_code=404, detail=f"No research result found for session: {session_id}")
    try:
        data = json.loads(result_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=500,
            detail="Stored research result is corrupted or unreadable.",
        ) from exc
    if not isinstance(data, dict):
        raise HTTPException(
            status_code=500,
            detail="Stored research result has an invalid format.",
        )
    return data


def create_session(
    session_id: str | None = None,
    owner_id: str | None = None,
) -> dict[str, Any]:
    """Create a new session directory and initial metadata file."""
    resolved_id = validate_session_id(session_id) if session_id else uuid.uuid4().hex
    now = _utc_now()
    metadata: dict[str, Any] = {
        "session_id": resolved_id,
        "owner_id": owner_id,
        "created_at": now,
        "updated_at": now,
        "uploaded_document_count": 0,
        "documents": [],
        "research_status": "idle",
        "latest_research": None,
    }
    if get_settings().storage_backend == "cloud":
        try:
            return get_storage_backend().create_session(resolved_id, metadata)
        except StorageError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
    session_dir = get_session_dir(resolved_id)
    _write_metadata_atomic(session_dir, metadata)
    return metadata


def load_session(
    session_id: str,
    user: AuthenticatedUser | None = None,
) -> dict[str, Any]:
    """Load metadata for an existing session or raise HTTP 404."""
    validated = validate_session_id(session_id)
    if get_settings().storage_backend == "cloud":
        try:
            data = get_storage_backend().load_session(validated)
        except StorageError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        if data is None:
            raise HTTPException(status_code=404, detail=f"Session not found: {session_id}")
        _check_session_ownership(data, user)
        return data
    session_dir = get_session_dir(validated)
    if not session_dir.is_dir():
        raise HTTPException(status_code=404, detail=f"Session not found: {session_id}")
    meta_path = session_dir / _METADATA_FILENAME
    if not meta_path.is_file():
        # Legacy/direct session directory created without session.json
        if user is not None and user.auth_mode == "firebase":
            raise HTTPException(status_code=404, detail="Session not found.")
        now = _utc_now()
        return {
            "session_id": session_dir.name,
            "created_at": now,
            "updated_at": now,
            "uploaded_document_count": 0,
            "documents": [],
            "research_status": "idle",
            "latest_research": None,
        }
    data = json.loads(meta_path.read_text(encoding="utf-8"))
    _check_session_ownership(data, user)
    return data


def ensure_session(
    session_id: str | None = None,
    user: AuthenticatedUser | None = None,
) -> dict[str, Any]:
    """Return an existing session or create a new one if absent."""
    owner_id = _owner_filter(user)
    if not session_id:
        return create_session(owner_id=owner_id)
    validated = validate_session_id(session_id)
    if get_settings().storage_backend == "cloud":
        try:
            existing = get_storage_backend().load_session(validated)
        except StorageError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        if existing is not None:
            _check_session_ownership(existing, user)
            return existing
        return create_session(validated, owner_id=owner_id)
    session_dir = get_session_dir(validated)
    if (session_dir / _METADATA_FILENAME).is_file():
        return load_session(validated, user=user)
    return create_session(validated, owner_id=owner_id)


def record_uploaded_documents(
    session_id: str,
    new_documents: list[dict[str, Any]],
) -> dict[str, Any]:
    """Append document metadata (never full text) to a session."""
    meta = ensure_session(session_id)
    sanitized = [
        {
            "document_id": d.get("document_id"),
            "filename": d.get("filename"),
            "stored_name": d.get("stored_name"),
            "file_type": d.get("file_type"),
            "extracted_text_length": d.get("extracted_text_length", 0),
            "ingestion_status": d.get("ingestion_status"),
        }
        for d in new_documents
    ]
    meta["documents"] = list(meta.get("documents", [])) + sanitized
    meta["uploaded_document_count"] = len(meta["documents"])
    meta["updated_at"] = _utc_now()
    if get_settings().storage_backend == "cloud":
        try:
            get_storage_backend().save_session(meta["session_id"], meta)
        except StorageError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
    else:
        _write_metadata_atomic(get_session_dir(meta["session_id"]), meta)
    return meta


def record_research_status(
    session_id: str,
    status: str,
    latest_research: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Update a session's research status and latest research metadata."""
    meta = load_session(session_id)
    meta["research_status"] = status
    if latest_research is not None:
        meta["latest_research"] = latest_research
    meta["updated_at"] = _utc_now()
    if get_settings().storage_backend == "cloud":
        try:
            get_storage_backend().save_session(meta["session_id"], meta)
        except StorageError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
    else:
        _write_metadata_atomic(get_session_dir(meta["session_id"]), meta)
    return meta


def list_sessions(user: AuthenticatedUser | None = None) -> list[dict[str, Any]]:
    """List saved sessions from the configured storage backend, newest first (metadata only)."""
    owner_id = _owner_filter(user)
    if get_settings().storage_backend == "cloud":
        try:
            raw_items = get_storage_backend().list_sessions(owner_id=owner_id)
        except StorageError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return [
            {
                "session_id": data.get("session_id", ""),
                "created_at": data.get("created_at", ""),
                "updated_at": data.get("updated_at", ""),
                "uploaded_document_count": data.get("uploaded_document_count", 0),
                "research_status": data.get("research_status", "idle"),
                "latest_question": (
                    data["latest_research"].get("question", "")
                    if isinstance(data.get("latest_research"), dict)
                    else ""
                ),
                "runs_count": data.get("runs_count", 0),
            }
            for data in raw_items
            if isinstance(data, dict)
        ]
    base_dir = Path(get_settings().upload_dir).resolve()
    if not base_dir.is_dir():
        return []
    items: list[dict[str, Any]] = []
    for entry in base_dir.iterdir():
        if not entry.is_dir() or not _SAFE_SESSION_RE.match(entry.name):
            continue
        meta_path = entry / _METADATA_FILENAME
        if not meta_path.is_file():
            continue
        try:
            data = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        if owner_id is not None and data.get("owner_id") != owner_id:
            continue
        runs_dir = entry / _RUNS_DIRNAME
        runs_count = len(list(runs_dir.glob("*.json"))) if runs_dir.is_dir() else 0
        latest = data.get("latest_research")
        latest_question = latest.get("question", "") if isinstance(latest, dict) else ""
        items.append(
            {
                "session_id": entry.name,
                "created_at": data.get("created_at", ""),
                "updated_at": data.get("updated_at", ""),
                "uploaded_document_count": data.get("uploaded_document_count", 0),
                "research_status": data.get("research_status", "idle"),
                "latest_question": latest_question,
                "runs_count": runs_count,
            }
        )
    items.sort(key=lambda x: x.get("updated_at", ""), reverse=True)
    return items


@router.get("")
def list_sessions_endpoint(
    user: AuthenticatedUser = Depends(require_auth),
) -> list[dict[str, Any]]:
    """List all saved research sessions owned by the caller, newest first."""
    return list_sessions(user=user)


@router.post("", status_code=201, dependencies=[Depends(rate_limit_sessions_create)])
def create_session_endpoint(
    user: AuthenticatedUser = Depends(require_auth),
) -> dict[str, Any]:
    """Create a new research session owned by the caller."""
    return create_session(owner_id=_owner_filter(user))


@router.get("/{session_id}")
def get_session_endpoint(
    session_id: str,
    user: AuthenticatedUser = Depends(require_auth),
) -> dict[str, Any]:
    """Retrieve metadata and status for a research session owned by the caller."""
    return load_session(session_id, user=user)


@router.get("/{session_id}/result")
def get_session_result_endpoint(
    session_id: str,
    user: AuthenticatedUser = Depends(require_auth),
) -> dict[str, Any]:
    """Retrieve the latest persisted research result for a session owned by the caller."""
    return load_session_result(session_id, user=user)


@router.get("/{session_id}/runs")
def list_session_runs_endpoint(
    session_id: str,
    user: AuthenticatedUser = Depends(require_auth),
) -> list[dict[str, Any]]:
    """List persisted research runs for a session owned by the caller, newest first."""
    return list_session_runs(session_id, user=user)


@router.get("/{session_id}/runs/{run_id}")
def get_session_run_endpoint(
    session_id: str,
    run_id: str,
    user: AuthenticatedUser = Depends(require_auth),
) -> dict[str, Any]:
    """Retrieve a specific persisted research run for a session owned by the caller."""
    return load_session_run(session_id, run_id, user=user)
