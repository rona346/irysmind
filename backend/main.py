from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from backend.config import get_settings, load_dotenv
from backend.documents import router as documents_router
from backend.research import router as research_router
from backend.sessions import router as sessions_router

load_dotenv()
settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(sessions_router)
app.include_router(documents_router)
app.include_router(research_router)

FRONTEND_DIST_DIR = Path(__file__).resolve().parent.parent / "frontend" / "dist"


@app.get("/health")
def health() -> dict[str, str]:
    """Return service health status."""
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.app_version,
        "environment": settings.environment,
    }


@app.get("/{full_path:path}", include_in_schema=False)
def serve_frontend(full_path: str) -> FileResponse:
    """Serve built SPA assets and index.html without intercepting API or health routes."""
    if full_path == "api" or full_path.startswith("api/") or full_path == "health":
        raise HTTPException(status_code=404, detail="Not found.")
    dist_dir = FRONTEND_DIST_DIR.resolve()
    index_file = dist_dir / "index.html"
    if not dist_dir.is_dir() or not index_file.is_file():
        raise HTTPException(status_code=404, detail="Frontend build not found.")
    if full_path:
        candidate = (dist_dir / full_path).resolve()
        if candidate.is_relative_to(dist_dir) and candidate.is_file():
            return FileResponse(candidate)
    return FileResponse(index_file)
