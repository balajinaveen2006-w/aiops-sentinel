"""Integration tests for FastAPI telemetry & multi-agent endpoints."""

import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT_DIR / "web_portal"
for p in (str(ROOT_DIR), str(WEB_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "aiops_sentinel.settings")
import django  # noqa: E402

django.setup()

from fastapi.testclient import TestClient  # noqa: E402

from ai_service.main import app  # noqa: E402
from sentinel.models import Application  # noqa: E402


def test_fastapi_health_and_analytics():
    client = TestClient(app)
    res = client.get("/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"
    assert data["database_connected"] is True

    ana = client.get("/api/v1/analytics/summary")
    assert ana.status_code == 200
    assert "total_logs" in ana.json()


def test_fastapi_authenticated_ingestion():
    client = TestClient(app)
    # Missing API key should return 401
    bad = client.post("/api/v1/logs/ingest", json={"raw_lines": ["2026-12-03T10:00:00Z INFO ok"]})
    assert bad.status_code == 401

    app_obj = Application.objects.first()
    if app_obj:
        good = client.post(
            "/api/v1/logs/ingest",
            headers={"X-App-API-Key": app_obj.api_key},
            json={
                "raw_lines": [
                    "2026-12-03T12:00:00Z INFO [api] Ping ok",
                    "2026-12-03T12:00:01Z INFO [api] Pong ok",
                ],
                "source_type": "API_TEST",
            },
        )
        assert good.status_code == 200
        assert good.json()["ingested_count"] == 2
