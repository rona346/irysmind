from __future__ import annotations

import re
import tempfile
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from backend.auth import AuthenticatedUser, require_api_token, require_auth
from backend.config import get_settings
from backend.rate_limit import rate_limit_documents_upload
from backend.sessions import (
    ensure_session,
    get_session_dir,
    record_uploaded_documents,
)
from backend.storage import StorageError, get_storage_backend
from src.ingestion import ingest_file

router = APIRouter(
    prefix="/api/v1/documents",
    tags=["documents"],
    dependencies=[Depends(require_api_token)],
)

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".xlsx"}
_PDF_SIGNATURE = b"%PDF-"
_ZIP_SIGNATURES = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")
_SAFE_STEM_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _validate_file_signature(content: bytes, ext: str, original_name: str) -> None:
    """Validate basic file signatures to catch extension/content mismatches."""
    if not content:
        raise HTTPException(
            status_code=400,
            detail=f"Uploaded file '{original_name}' is empty.",
        )
    if ext == ".pdf" and not content.startswith(_PDF_SIGNATURE):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid PDF file signature for '{original_name}'.",
        )
    if ext in {".docx", ".xlsx"} and not content.startswith(_ZIP_SIGNATURES):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid Office document signature for '{original_name}'.",
        )


def _safe_filename(original_name: str, ext: str) -> str:
    stem = Path(original_name).stem or "document"
    safe_stem = _SAFE_STEM_RE.sub("_", stem).strip("._-") or "document"
    return f"{uuid.uuid4().hex}_{safe_stem[:80]}{ext}"


def _run_ingest(stored_path: Path) -> tuple[str | None, int, str, str | None]:
    try:
        doc = ingest_file(stored_path)
        text = doc.text or ""
        if text.startswith("(error reading ") and text.endswith(")"):
            return doc.id, 0, "failed", text
        return doc.id, len(text), "ingested", None
    except Exception as exc:
        return None, 0, "failed", str(exc)


@router.post("/upload", dependencies=[Depends(rate_limit_documents_upload)])
async def upload_documents(
    files: list[UploadFile] = File(...),
    session_id: str | None = Form(default=None),
    user: AuthenticatedUser = Depends(require_auth),
) -> dict[str, Any]:
    """Upload and ingest one or more PDF, DOCX, or XLSX documents."""
    settings = get_settings()
    if not files:
        raise HTTPException(status_code=400, detail="No files provided.")

    session_meta = ensure_session(session_id, user=user)
    resolved_session_id = session_meta["session_id"]
    owner_id = user.uid if user.auth_mode == "firebase" else session_meta.get("owner_id")
    max_bytes = settings.max_upload_bytes

    # Validate extensions before writing any files to disk.
    validated: list[tuple[UploadFile, str, str]] = []
    for upload in files:
        original_name = upload.filename or ""
        ext = Path(original_name).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Unsupported file type for '{original_name or 'unnamed'}'. "
                    "Only PDF, DOCX, and XLSX files are allowed."
                ),
            )
        validated.append((upload, original_name, ext))

    session_dir = get_session_dir(resolved_session_id)
    session_dir.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, Any]] = []
    for upload, original_name, ext in validated:
        content = await upload.read(max_bytes + 1)
        if len(content) > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=(
                    f"File '{original_name}' exceeds the maximum allowed size "
                    f"of {max_bytes // (1024 * 1024)} MB."
                ),
            )
        _validate_file_signature(content, ext, original_name)

        stored_name = _safe_filename(original_name, ext)
        if settings.storage_backend == "cloud":
            try:
                get_storage_backend().save_document(
                    resolved_session_id,
                    stored_name,
                    content,
                    owner_id=owner_id,
                )
            except StorageError as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc
            with tempfile.TemporaryDirectory() as tmp_dir:
                tmp_path = Path(tmp_dir) / stored_name
                tmp_path.write_bytes(content)
                stored_path = tmp_path
                document_id, extracted_text_length, ingestion_status, error = _run_ingest(stored_path)
        else:
            stored_path = session_dir / stored_name
            stored_path.write_bytes(content)
            document_id, extracted_text_length, ingestion_status, error = _run_ingest(stored_path)

        entry: dict[str, Any] = {
            "session_id": resolved_session_id,
            "owner_id": owner_id,
            "document_id": document_id,
            "filename": original_name,
            "stored_name": stored_name,
            "file_type": ext.lstrip("."),
            "extracted_text_length": extracted_text_length,
            "ingestion_status": ingestion_status,
        }
        if error is not None:
            entry["error"] = error
        results.append(entry)

    record_uploaded_documents(resolved_session_id, results)

    return {
        "session_id": resolved_session_id,
        "documents": results,
    }
