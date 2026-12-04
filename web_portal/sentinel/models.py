"""Normalized 12-table relational schema for AIOps Sentinel."""

from __future__ import annotations

import secrets
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone


def generate_api_key() -> str:
    """Generate a cryptographically random application API key."""
    return f"sentinel_{secrets.token_urlsafe(24)}"


class User(AbstractUser):
    """Table 1: Users (RBAC-enabled operator and admin accounts)."""

    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Administrator"
        MONITORING_USER = "MONITORING_USER", "Monitoring User"

    role = models.CharField(max_length=24, choices=Role.choices, default=Role.MONITORING_USER, db_index=True)
    department = models.CharField(max_length=100, blank=True, default="Site Reliability Engineering")
    phone = models.CharField(max_length=30, blank=True, default="")
    receive_email_alerts = models.BooleanField(default=True)

    class Meta:
        db_table = "users"

    @property
    def is_admin_role(self) -> bool:
        return self.role == self.Role.ADMIN or self.is_superuser


class Application(models.Model):
    """Table 2: Applications registered for log monitoring and AI analysis."""

    class Status(models.TextChoices):
        HEALTHY = "HEALTHY", "Healthy"
        DEGRADED = "DEGRADED", "Degraded"
        CRITICAL = "CRITICAL", "Critical"
        MAINTENANCE = "MAINTENANCE", "Maintenance"

    name = models.CharField(max_length=120, unique=True)
    environment = models.CharField(max_length=40, default="production")
    service_tier = models.CharField(max_length=40, default="Tier-1")
    endpoint_url = models.URLField(blank=True, default="")
    api_key = models.CharField(max_length=128, unique=True, default=generate_api_key)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.HEALTHY, db_index=True)
    health_score = models.FloatField(default=100.0)
    owner = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="owned_applications")
    last_log_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "applications"
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.environment})"


class ApplicationLog(models.Model):
    """Table 3: ApplicationLogs storing raw and parsed structured log events."""

    class Level(models.TextChoices):
        DEBUG = "DEBUG", "DEBUG"
        INFO = "INFO", "INFO"
        WARNING = "WARNING", "WARNING"
        ERROR = "ERROR", "ERROR"
        CRITICAL = "CRITICAL", "CRITICAL"

    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="logs")
    timestamp = models.DateTimeField(default=timezone.now, db_index=True)
    level = models.CharField(max_length=16, choices=Level.choices, default=Level.INFO, db_index=True)
    service_name = models.CharField(max_length=100, default="core-service", db_index=True)
    template_id = models.CharField(max_length=32, db_index=True)
    template = models.TextField()
    message = models.TextField()
    raw_line = models.TextField()
    error_code = models.CharField(max_length=64, blank=True, default="")
    source_type = models.CharField(max_length=24, default="API")  # API or FILE_UPLOAD
    ingested_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "application_logs"
        ordering = ["-timestamp"]
        indexes = [
            models.Index(fields=["application", "timestamp"]),
            models.Index(fields=["application", "level", "timestamp"]),
        ]

    def __str__(self) -> str:
        return f"[{self.level}] {self.application.name}: {self.message[:60]}"


class Incident(models.Model):
    """Table 4: Incidents detected by the multi-agent and anomaly engines."""

    class Severity(models.TextChoices):
        LOW = "LOW", "Low"
        MEDIUM = "MEDIUM", "Medium"
        HIGH = "HIGH", "High"
        CRITICAL = "CRITICAL", "Critical"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        INVESTIGATING = "INVESTIGATING", "Investigating"
        AWAITING_APPROVAL = "AWAITING_APPROVAL", "Awaiting Approval"
        RESOLVED = "RESOLVED", "Resolved"
        CLOSED = "CLOSED", "Closed"

    incident_code = models.CharField(max_length=32, unique=True)
    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="incidents")
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    severity = models.CharField(max_length=16, choices=Severity.choices, default=Severity.MEDIUM, db_index=True)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.OPEN, db_index=True)
    priority_score = models.FloatField(default=50.0, db_index=True)
    priority_factors_json = models.JSONField(default=dict, blank=True)
    affected_services = models.JSONField(default=list, blank=True)
    assigned_to = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="assigned_incidents")
    detected_at = models.DateTimeField(default=timezone.now, db_index=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "incidents"
        ordering = ["-priority_score", "-detected_at"]
        indexes = [
            models.Index(fields=["status", "severity"]),
            models.Index(fields=["application", "detected_at"]),
        ]

    @property
    def resolution_minutes(self) -> float | None:
        if self.resolved_at and self.detected_at:
            return round((self.resolved_at - self.detected_at).total_seconds() / 60.0, 2)
        return None

    def __str__(self) -> str:
        return f"{self.incident_code} - {self.title}"


class Anomaly(models.Model):
    """Table 5: Anomalies detected in sliding telemetry windows."""

    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="anomalies")
    incident = models.ForeignKey(Incident, on_delete=models.SET_NULL, null=True, blank=True, related_name="anomalies")
    window_start = models.DateTimeField(db_index=True)
    window_end = models.DateTimeField()
    anomaly_type = models.CharField(max_length=64, db_index=True)
    anomaly_score = models.FloatField()
    z_score = models.FloatField(default=0.0)
    iforest_score = models.FloatField(default=0.0)
    error_count = models.IntegerField(default=0)
    warning_count = models.IntegerField(default=0)
    critical_count = models.IntegerField(default=0)
    dominant_template_id = models.CharField(max_length=32, blank=True, default="")
    dominant_template = models.TextField(blank=True, default="")
    summary = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "anomalies"
        ordering = ["-window_start"]


class AgentExecution(models.Model):
    """Table 6: AgentExecutions tracing each of the 7 LangGraph agents per run."""

    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="agent_executions")
    incident = models.ForeignKey(Incident, on_delete=models.SET_NULL, null=True, blank=True, related_name="agent_executions")
    run_id = models.CharField(max_length=64, db_index=True)
    agent_name = models.CharField(max_length=80)
    step_order = models.IntegerField(default=1)
    status = models.CharField(max_length=24, default="COMPLETED")
    used_gemini = models.BooleanField(default=False)
    input_summary = models.TextField(blank=True, default="")
    output_summary = models.TextField(blank=True, default="")
    duration_ms = models.FloatField(default=0.0)
    executed_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "agent_executions"
        ordering = ["-executed_at", "step_order"]


class RootCauseResult(models.Model):
    """Table 7: RootCauseResults storing ranked RCA candidates and supporting log evidence."""

    incident = models.ForeignKey(Incident, on_delete=models.CASCADE, related_name="root_causes")
    rank = models.IntegerField(default=1)
    template_id = models.CharField(max_length=32)
    template = models.TextField()
    service_name = models.CharField(max_length=100)
    probable_cause_category = models.CharField(max_length=120)
    confidence_score = models.FloatField()
    precedence_score = models.FloatField(default=0.0)
    severity_share = models.FloatField(default=0.0)
    fan_out_score = models.FloatField(default=0.0)
    historical_match = models.FloatField(default=0.5)
    occurrence_count = models.IntegerField(default=1)
    explanation = models.TextField()
    evidence_samples = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "root_cause_results"
        ordering = ["incident", "rank"]


class ResolutionRecommendation(models.Model):
    """Table 8: ResolutionRecommendations containing safe step-by-step plans."""

    class ApprovalStatus(models.TextChoices):
        PENDING = "PENDING", "Pending Approval"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        EXECUTED = "EXECUTED", "Executed & Verified"

    incident = models.ForeignKey(Incident, on_delete=models.CASCADE, related_name="recommendations")
    action_code = models.CharField(max_length=64)
    title = models.CharField(max_length=200)
    risk_level = models.CharField(max_length=20, default="LOW")
    target_service = models.CharField(max_length=100, default="core-service")
    description = models.TextField()
    steps_json = models.JSONField(default=list)
    validation_notes = models.JSONField(default=list, blank=True)
    approval_status = models.CharField(max_length=24, choices=ApprovalStatus.choices, default=ApprovalStatus.PENDING, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "resolution_recommendations"
        ordering = ["-created_at"]


class ResolutionApproval(models.Model):
    """Table 9: ResolutionApprovals tracking explicit human authorization decisions."""

    recommendation = models.OneToOneField(ResolutionRecommendation, on_delete=models.CASCADE, related_name="approval")
    reviewed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name="reviewed_approvals")
    decision = models.CharField(max_length=20)  # APPROVED or REJECTED
    comments = models.TextField(blank=True, default="")
    decided_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "resolution_approvals"
        ordering = ["-decided_at"]


class ResolutionHistory(models.Model):
    """Table 10: ResolutionHistory logging safe action execution and post-action verification."""

    incident = models.ForeignKey(Incident, on_delete=models.CASCADE, related_name="resolution_history")
    recommendation = models.ForeignKey(ResolutionRecommendation, on_delete=models.SET_NULL, null=True, blank=True)
    executed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    action_code = models.CharField(max_length=64)
    execution_status = models.CharField(max_length=32, default="EXECUTED_AND_VERIFIED")
    verified_resolved = models.BooleanField(default=False)
    verification_checks = models.JSONField(default=list, blank=True)
    notes = models.TextField(blank=True, default="")
    executed_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "resolution_history"
        ordering = ["-executed_at"]


class Notification(models.Model):
    """Table 11: Notifications for critical incidents, new detections, and resolutions."""

    class Category(models.TextChoices):
        CRITICAL_ALERT = "CRITICAL_ALERT", "Critical Alert"
        NEW_INCIDENT = "NEW_INCIDENT", "New Incident"
        RESOLUTION = "RESOLUTION", "Resolution"
        SYSTEM = "SYSTEM", "System"

    recipient = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True, related_name="notifications")
    incident = models.ForeignKey(Incident, on_delete=models.SET_NULL, null=True, blank=True)
    category = models.CharField(max_length=24, choices=Category.choices, default=Category.NEW_INCIDENT)
    title = models.CharField(max_length=200)
    message = models.TextField()
    is_read = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "notifications"
        ordering = ["-created_at"]


class AuditLog(models.Model):
    """Table 12: AuditLogs recording security-sensitive actions across the platform."""

    actor = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    action = models.CharField(max_length=100, db_index=True)
    target_type = models.CharField(max_length=64, blank=True, default="")
    target_id = models.CharField(max_length=64, blank=True, default="")
    ip_address = models.CharField(max_length=45, blank=True, default="")
    details = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "audit_logs"
        ordering = ["-created_at"]
