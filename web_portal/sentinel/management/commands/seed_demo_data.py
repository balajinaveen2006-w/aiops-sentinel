"""Seeds clearly labeled sample testing applications and sample incident logs."""

from __future__ import annotations

import os
import secrets
from pathlib import Path

from django.core.management.base import BaseCommand

from sentinel.models import Application, User
from sentinel.services import ingest_and_analyze_logs


class Command(BaseCommand):
    help = "Seed sample testing applications, users, and sample fault logs (for testing only)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--password",
            type=str,
            default=os.getenv("SENTINEL_SEED_PASSWORD", ""),
            help="Password for seeded testing accounts (if omitted, a random password is generated and printed).",
        )

    def handle(self, *args, **options):
        password = options["password"].strip() or secrets.token_urlsafe(10)

        admin_user, created_admin = User.objects.get_or_create(
            username="sentinel_admin",
            defaults={
                "email": "admin@aiops-sentinel.local",
                "role": User.Role.ADMIN,
                "is_staff": True,
                "is_superuser": True,
                "department": "Platform Reliability",
            },
        )
        if created_admin:
            admin_user.set_password(password)
            admin_user.save()

        monitor_user, created_mon = User.objects.get_or_create(
            username="sentinel_analyst",
            defaults={
                "email": "analyst@aiops-sentinel.local",
                "role": User.Role.MONITORING_USER,
                "department": "NOC Monitoring",
            },
        )
        if created_mon:
            monitor_user.set_password(password)
            monitor_user.save()

        apps_spec = [
            ("ecommerce-checkout-api", "production", "Tier-1"),
            ("identity-auth-gateway", "production", "Tier-1"),
            ("payment-settlement-worker", "staging", "Tier-2"),
        ]
        created_apps = {}
        for name, env, tier in apps_spec:
            app, _ = Application.objects.get_or_create(
                name=name,
                defaults={"environment": env, "service_tier": tier, "owner": admin_user},
            )
            created_apps[name] = app

        sample_dir = Path(__file__).resolve().parents[4] / "sample_data"
        sample_mapping = {
            "ecommerce-checkout-api": sample_dir / "ecommerce_checkout_outage.log",
            "identity-auth-gateway": sample_dir / "auth_service_bruteforce.log",
            "payment-settlement-worker": sample_dir / "payment_gateway_latency.log",
        }

        for app_name, log_path in sample_mapping.items():
            app = created_apps[app_name]
            if log_path.exists() and app.logs.count() == 0:
                lines = log_path.read_text(encoding="utf-8").splitlines()
                ingest_and_analyze_logs(app, lines, source_type="SAMPLE_TEST_DATASET", actor=admin_user, prefer_fastapi=False)

        self.stdout.write(self.style.SUCCESS("Sample testing environment seeded successfully."))
        if created_admin or created_mon:
            self.stdout.write(f"  Testing Admin Username   : sentinel_admin")
            self.stdout.write(f"  Testing Analyst Username : sentinel_analyst")
            self.stdout.write(f"  Assigned Password        : {password}")
