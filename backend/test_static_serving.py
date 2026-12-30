from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import main


def test_serves_index_and_assets_and_preserves_api_and_health(tmp_path: Path) -> None:
    dist_dir = tmp_path / "dist"
    assets_dir = dist_dir / "assets"
    assets_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text("<html><body>IrysMind SPA</body></html>", encoding="utf-8")
    (assets_dir / "app.js").write_text("console.log('ok');", encoding="utf-8")

    client = TestClient(main.app)
    with patch.object(main, "FRONTEND_DIST_DIR", dist_dir):
        # /health preserved
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"

        # Root serves index.html
        root = client.get("/")
        assert root.status_code == 200
        assert "IrysMind SPA" in root.text

        # Static asset served
        asset = client.get("/assets/app.js")
        assert asset.status_code == 200
        assert "console.log('ok')" in asset.text

        # SPA fallback serves index.html for client routes
        spa = client.get("/reports/123")
        assert spa.status_code == 200
        assert "IrysMind SPA" in spa.text

        # Unknown /api/* routes are never intercepted by SPA fallback
        api_miss = client.get("/api/v1/does-not-exist")
        assert api_miss.status_code == 404
        assert "IrysMind SPA" not in api_miss.text
