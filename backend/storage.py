from __future__ import annotations

import json
import os
import re
import uuid
from pathlib import Path
from typing import Any, Protocol

from backend.config import get_settings

_SAFE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


def _validate_path_segment(value: str, label: str) -> str:
    """Validate a single GCS/local path segment to prevent traversal or prefix injection."""
    if not value or "/" in value or "\\" in value or ".." in value or "\x00" in value:
        raise StorageError(f"Invalid {label}.")
    if not _SAFE_SEGMENT_RE.match(value):
        raise StorageError(f"Invalid {label}.")
    return value


class StorageError(RuntimeError):
    """Raised when a backing storage operation fails."""


class StorageBackend(Protocol):
    """Minimal storage interface for sessions, documents, results, and runs."""

    def create_session(self, session_id: str, metadata: dict[str, Any]) -> dict[str, Any]: ...
    def load_session(self, session_id: str) -> dict[str, Any] | None: ...
    def save_session(self, session_id: str, metadata: dict[str, Any]) -> None: ...
    def list_sessions(self, owner_id: str | None = None) -> list[dict[str, Any]]: ...
    def save_document(
        self,
        session_id: str,
        stored_name: str,
        content: bytes,
        owner_id: str | None = None,
    ) -> str: ...
    def read_document(
        self,
        session_id: str,
        stored_name: str,
        owner_id: str | None = None,
    ) -> bytes | None: ...
    def save_result(self, session_id: str, run_id: str, result: dict[str, Any]) -> None: ...
    def load_latest_result(self, session_id: str) -> dict[str, Any] | None: ...
    def list_runs(self, session_id: str) -> list[dict[str, Any]]: ...
    def load_run(self, session_id: str, run_id: str) -> dict[str, Any] | None: ...


class LocalStorageBackend:
    """Local filesystem adapter matching the existing data/uploads layout."""

    def __init__(self, upload_dir: str | Path) -> None:
        self.base_dir = Path(upload_dir).resolve()

    def _session_dir(self, session_id: str) -> Path:
        session_dir = (self.base_dir / session_id).resolve()
        if not session_dir.is_relative_to(self.base_dir) or session_dir == self.base_dir:
            raise StorageError("Invalid session path.")
        return session_dir

    def _write_json_atomic(self, target_dir: Path, filename: str, data: dict[str, Any]) -> None:
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / filename
        tmp = target_dir / f"{filename}.{uuid.uuid4().hex}.tmp"
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(tmp, target)

    def create_session(self, session_id: str, metadata: dict[str, Any]) -> dict[str, Any]:
        self._write_json_atomic(self._session_dir(session_id), "session.json", metadata)
        return metadata

    def load_session(self, session_id: str) -> dict[str, Any] | None:
        path = self._session_dir(session_id) / "session.json"
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise StorageError("Stored session metadata is unreadable.") from exc
        return data if isinstance(data, dict) else None

    def save_session(self, session_id: str, metadata: dict[str, Any]) -> None:
        self._write_json_atomic(self._session_dir(session_id), "session.json", metadata)

    def list_sessions(self, owner_id: str | None = None) -> list[dict[str, Any]]:
        if not self.base_dir.is_dir():
            return []
        items: list[dict[str, Any]] = []
        for entry in self.base_dir.iterdir():
            if not entry.is_dir():
                continue
            meta_path = entry / "session.json"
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
            items.append(data)
        items.sort(key=lambda x: x.get("updated_at", ""), reverse=True)
        return items

    def save_document(
        self,
        session_id: str,
        stored_name: str,
        content: bytes,
        owner_id: str | None = None,
    ) -> str:
        session_dir = self._session_dir(session_id)
        session_dir.mkdir(parents=True, exist_ok=True)
        target = (session_dir / stored_name).resolve()
        if not target.is_relative_to(session_dir):
            raise StorageError("Invalid document path.")
        target.write_bytes(content)
        return str(target)

    def read_document(
        self,
        session_id: str,
        stored_name: str,
        owner_id: str | None = None,
    ) -> bytes | None:
        session_dir = self._session_dir(session_id)
        target = (session_dir / stored_name).resolve()
        if not target.is_relative_to(session_dir) or not target.is_file():
            return None
        return target.read_bytes()

    def save_result(self, session_id: str, run_id: str, result: dict[str, Any]) -> None:
        session_dir = self._session_dir(session_id)
        self._write_json_atomic(session_dir, "result.json", result)
        self._write_json_atomic(session_dir / "runs", f"{run_id}.json", result)

    def load_latest_result(self, session_id: str) -> dict[str, Any] | None:
        path = self._session_dir(session_id) / "result.json"
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise StorageError("Stored research result is unreadable.") from exc
        return data if isinstance(data, dict) else None

    def list_runs(self, session_id: str) -> list[dict[str, Any]]:
        runs_dir = self._session_dir(session_id) / "runs"
        if not runs_dir.is_dir():
            return []
        runs: list[dict[str, Any]] = []
        for path in sorted(runs_dir.glob("*.json"), key=lambda p: p.name, reverse=True):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if isinstance(data, dict):
                runs.append({"run_id": path.stem, **data})
        return runs

    def load_run(self, session_id: str, run_id: str) -> dict[str, Any] | None:
        runs_dir = (self._session_dir(session_id) / "runs").resolve()
        target = (runs_dir / f"{run_id}.json").resolve()
        if not target.is_relative_to(runs_dir) or not target.is_file():
            return None
        try:
            data = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise StorageError("Stored research run is unreadable.") from exc
        return data if isinstance(data, dict) else None


class CloudStorageBackend:
    """Google Cloud Storage (documents) + Firestore (sessions, results, runs) adapter.

    Google Cloud SDK libraries are imported lazily so local mode needs no GCP packages
    or credentials. Uploaded blobs are always private (no public ACLs).
    """

    def __init__(
        self,
        bucket_name: str,
        collection_name: str = "irysmind_sessions",
        project: str | None = None,
        *,
        gcs_client: Any = None,
        firestore_client: Any = None,
    ) -> None:
        if not bucket_name:
            raise StorageError("IRYSMIND_GCS_BUCKET must be set for cloud storage mode.")
        if gcs_client is None:
            from google.cloud import storage as gcs

            gcs_client = gcs.Client(project=project or None)
        if firestore_client is None:
            from google.cloud import firestore

            firestore_client = firestore.Client(project=project or None)

        self._bucket = gcs_client.bucket(bucket_name)
        self._collection = firestore_client.collection(collection_name)

    def _blob_path(
        self,
        session_id: str,
        stored_name: str,
        owner_id: str | None = None,
    ) -> str:
        safe_session = _validate_path_segment(session_id, "session_id")
        safe_name = _validate_path_segment(stored_name, "stored_name")
        if owner_id is not None:
            safe_owner = _validate_path_segment(owner_id, "owner_id")
            return f"users/{safe_owner}/sessions/{safe_session}/documents/{safe_name}"
        return f"sessions/{safe_session}/documents/{safe_name}"

    def create_session(self, session_id: str, metadata: dict[str, Any]) -> dict[str, Any]:
        try:
            self._collection.document(session_id).set(metadata)
            return metadata
        except Exception as exc:
            raise StorageError(f"Failed to create cloud session: {exc}") from exc

    def load_session(self, session_id: str) -> dict[str, Any] | None:
        try:
            snap = self._collection.document(session_id).get()
            if not snap.exists:
                return None
            return snap.to_dict()
        except Exception as exc:
            raise StorageError(f"Failed to load cloud session: {exc}") from exc

    def save_session(self, session_id: str, metadata: dict[str, Any]) -> None:
        try:
            self._collection.document(session_id).set(metadata)
        except Exception as exc:
            raise StorageError(f"Failed to save cloud session: {exc}") from exc

    def list_sessions(self, owner_id: str | None = None) -> list[dict[str, Any]]:
        try:
            query = (
                self._collection.where("owner_id", "==", owner_id)
                if owner_id is not None
                else self._collection
            )
            items = [doc.to_dict() for doc in query.stream() if doc.to_dict()]
            items.sort(key=lambda x: x.get("updated_at", ""), reverse=True)
            return items
        except Exception as exc:
            raise StorageError(f"Failed to list cloud sessions: {exc}") from exc

    def save_document(
        self,
        session_id: str,
        stored_name: str,
        content: bytes,
        owner_id: str | None = None,
    ) -> str:
        try:
            blob_path = self._blob_path(session_id, stored_name, owner_id=owner_id)
            blob = self._bucket.blob(blob_path)
            blob.upload_from_string(content)
            return f"gs://{self._bucket.name}/{blob_path}"
        except Exception as exc:
            raise StorageError(f"Failed to upload document to GCS: {exc}") from exc

    def read_document(
        self,
        session_id: str,
        stored_name: str,
        owner_id: str | None = None,
    ) -> bytes | None:
        try:
            blob = self._bucket.blob(self._blob_path(session_id, stored_name, owner_id=owner_id))
            if not blob.exists():
                return None
            return blob.download_as_bytes()
        except Exception as exc:
            raise StorageError(f"Failed to read document from GCS: {exc}") from exc

    def save_result(self, session_id: str, run_id: str, result: dict[str, Any]) -> None:
        try:
            doc_ref = self._collection.document(session_id)
            doc_ref.collection("meta").document("latest_result").set(result)
            doc_ref.collection("runs").document(run_id).set({"run_id": run_id, **result})
        except Exception as exc:
            raise StorageError(f"Failed to persist cloud research result: {exc}") from exc

    def load_latest_result(self, session_id: str) -> dict[str, Any] | None:
        try:
            snap = (
                self._collection.document(session_id)
                .collection("meta")
                .document("latest_result")
                .get()
            )
            return snap.to_dict() if snap.exists else None
        except Exception as exc:
            raise StorageError(f"Failed to load latest cloud result: {exc}") from exc

    def list_runs(self, session_id: str) -> list[dict[str, Any]]:
        try:
            runs = [
                doc.to_dict()
                for doc in self._collection.document(session_id).collection("runs").stream()
                if doc.to_dict()
            ]
            runs.sort(key=lambda r: r.get("run_id", ""), reverse=True)
            return runs
        except Exception as exc:
            raise StorageError(f"Failed to list cloud runs: {exc}") from exc

    def load_run(self, session_id: str, run_id: str) -> dict[str, Any] | None:
        try:
            snap = (
                self._collection.document(session_id)
                .collection("runs")
                .document(run_id)
                .get()
            )
            return snap.to_dict() if snap.exists else None
        except Exception as exc:
            raise StorageError(f"Failed to load cloud run: {exc}") from exc


def get_storage_backend() -> StorageBackend:
    """Return the configured storage backend (local by default)."""
    settings = get_settings()
    if settings.storage_backend == "cloud":
        return CloudStorageBackend(
            bucket_name=settings.gcs_bucket,
            collection_name=settings.firestore_collection,
            project=settings.gcp_project or None,
        )
    return LocalStorageBackend(settings.upload_dir)
