from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def load_dotenv(env_path: Path | None = None) -> None:
    """Load KEY=VALUE lines from the repository-root .env into os.environ.

    Existing environment variables always win; values are never logged or printed.
    """
    path = env_path or (Path(__file__).resolve().parent.parent / ".env")
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_DEFAULT_CORS_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"


def _parse_cors_origins(raw: str) -> tuple[str, ...]:
    origins: list[str] = []
    for item in raw.split(","):
        cleaned = item.strip().rstrip("/")
        if not cleaned or cleaned == "*":
            continue
        if cleaned not in origins:
            origins.append(cleaned)
    return tuple(origins)


def _positive_int(env_name: str, default: int) -> int:
    raw = os.getenv(env_name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value > 0 else default


@dataclass(frozen=True)
class Settings:
    """Environment-based configuration for the IrysMind API."""

    app_name: str = os.getenv("IRYSMIND_APP_NAME", "IrysMind — Stateful AI Research Swarm")
    app_version: str = os.getenv("IRYSMIND_APP_VERSION", "0.1.0")
    environment: str = os.getenv("IRYSMIND_ENV", "development")
    host: str = os.getenv("IRYSMIND_HOST", "127.0.0.1")
    port: int = int(os.getenv("IRYSMIND_PORT", "8000"))
    log_level: str = os.getenv("IRYSMIND_LOG_LEVEL", "info")
    upload_dir: str = os.getenv("IRYSMIND_UPLOAD_DIR", "data/uploads")
    max_upload_bytes: int = int(os.getenv("IRYSMIND_MAX_UPLOAD_BYTES", str(15 * 1024 * 1024)))
    api_token: str = os.getenv("IRYSMIND_API_TOKEN", "")
    auth_mode: str = "disabled"
    firebase_project_id: str = ""
    rate_limit_sessions_per_window: int = 20
    rate_limit_uploads_per_window: int = 15
    rate_limit_research_per_window: int = 6
    rate_limit_window_s: int = 60
    cors_origins: tuple[str, ...] = (
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    )
    storage_backend: str = "local"
    gcs_bucket: str = ""
    gcp_project: str = ""
    firestore_collection: str = "irysmind_sessions"


def get_settings() -> Settings:
    return Settings(
        app_name=os.getenv("IRYSMIND_APP_NAME", "IrysMind — Stateful AI Research Swarm"),
        app_version=os.getenv("IRYSMIND_APP_VERSION", "0.1.0"),
        environment=os.getenv("IRYSMIND_ENV", "development"),
        host=os.getenv("IRYSMIND_HOST", "127.0.0.1"),
        port=int(os.getenv("IRYSMIND_PORT", "8000")),
        log_level=os.getenv("IRYSMIND_LOG_LEVEL", "info"),
        upload_dir=os.getenv("IRYSMIND_UPLOAD_DIR", "data/uploads"),
        max_upload_bytes=int(os.getenv("IRYSMIND_MAX_UPLOAD_BYTES", str(15 * 1024 * 1024))),
        api_token=os.getenv("IRYSMIND_API_TOKEN", "").strip(),
        auth_mode=os.getenv("IRYSMIND_AUTH_MODE", "disabled").strip().lower() or "disabled",
        firebase_project_id=os.getenv("IRYSMIND_FIREBASE_PROJECT_ID", "").strip(),
        rate_limit_sessions_per_window=_positive_int("IRYSMIND_RATE_LIMIT_SESSIONS", 20),
        rate_limit_uploads_per_window=_positive_int("IRYSMIND_RATE_LIMIT_UPLOADS", 15),
        rate_limit_research_per_window=_positive_int("IRYSMIND_RATE_LIMIT_RESEARCH", 6),
        rate_limit_window_s=_positive_int("IRYSMIND_RATE_LIMIT_WINDOW_S", 60),
        cors_origins=_parse_cors_origins(
            os.getenv("IRYSMIND_CORS_ORIGINS", _DEFAULT_CORS_ORIGINS)
        ),
        storage_backend=os.getenv("IRYSMIND_STORAGE_BACKEND", "local").strip().lower() or "local",
        gcs_bucket=os.getenv("IRYSMIND_GCS_BUCKET", "").strip(),
        gcp_project=os.getenv("IRYSMIND_GCP_PROJECT", "").strip(),
        firestore_collection=os.getenv("IRYSMIND_FIRESTORE_COLLECTION", "irysmind_sessions").strip()
        or "irysmind_sessions",
    )
