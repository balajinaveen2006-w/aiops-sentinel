"""Integration tests for Django portal: Auth, RBAC, Ingestion, Safe Approval, and CSV/Excel/PDF Exports."""

from __future__ import annotations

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

from django.test import Client, TestCase, override_settings  # noqa: E402
from django.urls import reverse  # noqa: E402

from sentinel.models import Application, Incident, ResolutionRecommendation, User  # noqa: E402
from sentinel.services import approve_and_execute_recommendation, ingest_and_analyze_logs  # noqa: E402


@override_settings(ALLOWED_HOSTS=["127.0.0.1", "localhost", "testserver"])
class SentinelPortalTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username="test_admin",
            email="admin@test.local",
            password="StrongPassword!123",
            role=User.Role.ADMIN,
        )
        self.analyst = User.objects.create_user(
            username="test_analyst",
            email="analyst@test.local",
            password="StrongPassword!123",
            role=User.Role.MONITORING_USER,
        )
        self.app = Application.objects.create(name="billing-api", owner=self.admin)

    def test_auth_and_rbac_protection(self):
        client = Client()
        resp = client.get(reverse("admin_dashboard"))
        assert resp.status_code == 302  # Redirects to login

        client.login(username="test_analyst", password="StrongPassword!123")
        assert client.get(reverse("admin_dashboard")).status_code == 200
        # Monitoring user blocked from rotating admin API key
        rot = client.get(reverse("rotate_api_key", args=[self.app.id]))
        assert rot.status_code == 302

    def test_end_to_end_ingestion_approval_and_exports(self):
        lines = [
            "2026-12-03T10:00:00Z INFO [billing-api] Health ok",
            "2026-12-03T10:01:02Z ERROR [db-proxy] SQLSTATE[08006] Connection pool exhausted",
            "2026-12-03T10:01:06Z CRITICAL [billing-api] HTTP 502 Bad Gateway cascade",
        ]
        result = ingest_and_analyze_logs(self.app, lines, source_type="TEST", actor=self.admin, prefer_fastapi=False)
        assert result["incident_detected"] is True

        rec = ResolutionRecommendation.objects.first()
        assert rec is not None

        res = approve_and_execute_recommendation(rec, self.admin, decision="APPROVED", comments="Verified safe", execute_now=True)
        assert res["ok"] is True

        inc = Incident.objects.get(id=result["incident_id"])
        assert inc.status == Incident.Status.RESOLVED

        client = Client()
        client.login(username="test_admin", password="StrongPassword!123")
        for fmt in ("csv", "excel", "pdf"):
            r = client.get(f"{reverse('reports')}?export={fmt}")
            assert r.status_code == 200
            assert len(r.content) > 50
