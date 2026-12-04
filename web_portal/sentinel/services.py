"""Business services: Log Processing & Multi-Agent Bridge, Safe Remediation, Audit, Notifications, and Exports."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import timedelta
from typing import Any, Dict, List

import openpyxl
import requests
from django.conf import settings
from django.http import HttpResponse
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from core_engine.log_parser import parse_log_batch
from core_engine.multi_agent_graph import run_multi_agent_pipeline
from core_engine.safe_remediation import execute_safe_remediation, is_action_allowed
from sentinel.models import (
    AgentExecution,
    Anomaly,
    Application,
    ApplicationLog,
    AuditLog,
    Incident,
    Notification,
    ResolutionApproval,
    ResolutionHistory,
    ResolutionRecommendation,
    RootCauseResult,
    User,
)


def get_client_ip(request) -> str:
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "")


def record_audit(actor: User | None, action: str, target_type: str = "", target_id: str = "", details: str = "", ip_address: str = "") -> None:
    AuditLog.objects.create(
        actor=actor if (actor and actor.is_authenticated) else None,
        action=action,
        target_type=target_type,
        target_id=str(target_id),
        ip_address=ip_address,
        details=details,
    )


def create_system_notification(category: str, title: str, message: str, incident: Incident | None = None, recipient: User | None = None) -> None:
    Notification.objects.create(
        recipient=recipient,
        incident=incident,
        category=category,
        title=title,
        message=message,
    )


def ingest_and_analyze_logs(
    application: Application,
    raw_lines: List[str],
    source_type: str = "FILE_UPLOAD",
    actor: User | None = None,
    prefer_fastapi: bool = True,
) -> Dict[str, Any]:
    """Parse raw log lines, persist ApplicationLogs, run Anomaly + 7-Agent LangGraph pipeline, and persist outcomes.

    Calls FastAPI microservice first when reachable; seamlessly invokes shared core_engine if FastAPI is offline
    (e.g. inside isolated Django unit tests).
    """
    if prefer_fastapi:
        try:
            resp = requests.post(
                f"{settings.FASTAPI_BASE_URL}/api/v1/analyze/ingest-and-run",
                headers={"X-Service-Token": settings.SERVICE_API_TOKEN},
                json={
                    "application_id": application.id,
                    "application_name": application.name,
                    "source_type": source_type,
                    "raw_lines": raw_lines,
                },
                timeout=12,
            )
            if resp.status_code == 200:
                payload = resp.json()
                if payload.get("incident_id"):
                    inc = Incident.objects.filter(id=payload["incident_id"]).first()
                    if inc:
                        cat = (
                            Notification.Category.CRITICAL_ALERT
                            if inc.severity == Incident.Severity.CRITICAL
                            else Notification.Category.NEW_INCIDENT
                        )
                        create_system_notification(
                            category=cat,
                            title=f"{inc.severity} Incident Detected: {inc.incident_code}",
                            message=f"{inc.title} (Priority {inc.priority_score}/100)",
                            incident=inc,
                        )
                return payload
        except requests.RequestException:
            pass

    # In-process core_engine execution (guarantees identical deterministic behavior in tests/offline)
    parsed = parse_log_batch(raw_lines, default_service=application.name)
    if not parsed:
        return {"ingested_count": 0, "incident_detected": False, "message": "No valid log lines found."}

    log_objs = [
        ApplicationLog(
            application=application,
            timestamp=evt.timestamp,
            level=evt.level,
            service_name=evt.service_name,
            template_id=evt.template_id,
            template=evt.template,
            message=evt.message,
            raw_line=evt.raw_line,
            error_code=evt.error_code,
            source_type=source_type,
        )
        for evt in parsed
    ]
    ApplicationLog.objects.bulk_create(log_objs)
    application.last_log_at = parsed[-1].timestamp

    # Compute historical resolution rate for WTC-IPRCR
    total_inc = Incident.objects.filter(application=application).count()
    resolved_inc = Incident.objects.filter(application=application, status__in=[Incident.Status.RESOLVED, Incident.Status.CLOSED]).count()
    hist_rate = (resolved_inc / total_inc) if total_inc > 0 else 0.72

    state = run_multi_agent_pipeline(
        application_name=application.name,
        parsed_events=parsed,
        total_monitored_services=max(1, Application.objects.count()),
        historical_resolution_rate=hist_rate,
    )

    run_id = f"RUN-{uuid.uuid4().hex[:10].upper()}"
    incident_obj: Incident | None = None

    if state.get("incident_detected"):
        prio = state.get("priority_result", {})
        sev = prio.get("severity_label", "MEDIUM")
        inc_code = f"INC-{timezone.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:5].upper()}"

        incident_obj = Incident.objects.create(
            incident_code=inc_code,
            application=application,
            title=state.get("incident_title", f"Anomaly detected on {application.name}")[:250],
            description=state.get("executive_report", ""),
            severity=sev,
            status=Incident.Status.AWAITING_APPROVAL,
            priority_score=float(prio.get("priority_score", 50.0)),
            priority_factors_json=prio.get("factor_breakdown", {}),
            affected_services=state.get("log_summary", {}).get("services_observed", []),
            detected_at=parsed[-1].timestamp,
        )

        # Update application status & health score
        application.status = Application.Status.CRITICAL if sev == "CRITICAL" else Application.Status.DEGRADED
        application.health_score = max(15.0, round(100.0 - incident_obj.priority_score * 0.75, 1))
        application.save(update_fields=["status", "health_score", "last_log_at", "updated_at"])

        # Save Anomalies
        for anom in state.get("anomaly_report", {}).get("anomalies", []):
            Anomaly.objects.create(
                application=application,
                incident=incident_obj,
                window_start=anom.window_start,
                window_end=anom.window_end,
                anomaly_type=anom.anomaly_type,
                anomaly_score=anom.anomaly_score,
                z_score=anom.z_score,
                iforest_score=anom.iforest_score,
                error_count=anom.error_count,
                warning_count=anom.warning_count,
                critical_count=anom.critical_count,
                dominant_template_id=anom.dominant_template_id,
                dominant_template=anom.dominant_template,
                summary=anom.summary,
            )

        # Save RootCauseResults
        for cand in state.get("root_cause_candidates", []):
            RootCauseResult.objects.create(
                incident=incident_obj,
                rank=cand["rank"],
                template_id=cand["template_id"],
                template=cand["template"],
                service_name=cand["service_name"],
                probable_cause_category=cand["probable_cause_category"],
                confidence_score=cand["confidence_score"],
                precedence_score=cand["precedence_score"],
                severity_share=cand["severity_share"],
                fan_out_score=cand["fan_out_score"],
                historical_match=cand["historical_match"],
                occurrence_count=cand["occurrence_count"],
                explanation=state.get("rca_narrative", ""),
                evidence_samples=cand["evidence_samples"],
            )

        # Save ResolutionRecommendations
        val_notes = state.get("validation_notes", [])
        for rec in state.get("recommendations", []):
            ResolutionRecommendation.objects.create(
                incident=incident_obj,
                action_code=rec["action_code"],
                title=rec["title"],
                risk_level=rec["risk_level"],
                target_service=rec["target_service"],
                description=rec["description"],
                steps_json=rec["steps"],
                validation_notes=val_notes,
                approval_status=ResolutionRecommendation.ApprovalStatus.PENDING,
            )

        cat = Notification.Category.CRITICAL_ALERT if sev == "CRITICAL" else Notification.Category.NEW_INCIDENT
        create_system_notification(
            category=cat,
            title=f"{sev} Incident Detected: {incident_obj.incident_code}",
            message=f"{incident_obj.title} (Priority {incident_obj.priority_score}/100)",
            incident=incident_obj,
        )
    else:
        application.status = Application.Status.HEALTHY
        application.health_score = 98.0
        application.save(update_fields=["status", "health_score", "last_log_at", "updated_at"])

    # Save 7-agent execution traces
    for trace in state.get("agent_traces", []):
        AgentExecution.objects.create(
            application=application,
            incident=incident_obj,
            run_id=run_id,
            agent_name=trace["agent_name"],
            step_order=trace["step_order"],
            status=trace["status"],
            used_gemini=bool(state.get("used_gemini", False)),
            input_summary=trace["input_summary"],
            output_summary=trace["output_summary"],
            duration_ms=trace["duration_ms"],
        )

    if actor:
        record_audit(
            actor,
            "LOG_INGEST_AND_ANALYZE",
            "Application",
            application.id,
            f"Ingested {len(log_objs)} logs; incident_detected={bool(incident_obj)}",
        )

    return {
        "ingested_count": len(log_objs),
        "incident_detected": bool(incident_obj),
        "incident_id": incident_obj.id if incident_obj else None,
        "incident_code": incident_obj.incident_code if incident_obj else None,
        "run_id": run_id,
        "used_gemini": bool(state.get("used_gemini", False)),
    }


def approve_and_execute_recommendation(
    recommendation: ResolutionRecommendation,
    user: User,
    decision: str,
    comments: str = "",
    execute_now: bool = False,
    ip_address: str = "",
) -> Dict[str, Any]:
    """Process human approval/rejection and optionally execute allowlisted safe action."""
    if decision not in {"APPROVED", "REJECTED"}:
        return {"ok": False, "message": "Invalid approval decision."}

    allowed, reason = is_action_allowed(recommendation.action_code, recommendation.description)
    if decision == "APPROVED" and not allowed:
        return {"ok": False, "message": reason}

    ResolutionApproval.objects.update_or_create(
        recommendation=recommendation,
        defaults={
            "reviewed_by": user,
            "decision": decision,
            "comments": comments,
            "decided_at": timezone.now(),
        },
    )

    if decision == "REJECTED":
        recommendation.approval_status = ResolutionRecommendation.ApprovalStatus.REJECTED
        recommendation.save(update_fields=["approval_status"])
        record_audit(user, "RECOMMENDATION_REJECTED", "ResolutionRecommendation", recommendation.id, comments, ip_address)
        return {"ok": True, "message": "Recommendation rejected and logged."}

    recommendation.approval_status = ResolutionRecommendation.ApprovalStatus.APPROVED
    recommendation.save(update_fields=["approval_status"])
    record_audit(user, "RECOMMENDATION_APPROVED", "ResolutionRecommendation", recommendation.id, comments, ip_address)

    if not execute_now:
        return {"ok": True, "message": "Recommendation approved. Ready for safe execution."}

    # Execute strictly allowlisted safe remediation
    incident = recommendation.incident
    exec_result = execute_safe_remediation(
        action_code=recommendation.action_code,
        application_name=incident.application.name,
        approved_by=user.username,
    )

    if not exec_result["success"]:
        return {"ok": False, "message": str(exec_result["message"])}

    recommendation.approval_status = ResolutionRecommendation.ApprovalStatus.EXECUTED
    recommendation.save(update_fields=["approval_status"])

    ResolutionHistory.objects.create(
        incident=incident,
        recommendation=recommendation,
        executed_by=user,
        action_code=recommendation.action_code,
        execution_status=str(exec_result["status"]),
        verified_resolved=bool(exec_result["verified"]),
        verification_checks=list(exec_result.get("verification_checks", [])),
        notes=comments or str(exec_result["message"]),
    )

    if exec_result["verified"]:
        incident.status = Incident.Status.RESOLVED
        incident.resolved_at = timezone.now()
        incident.save(update_fields=["status", "resolved_at", "updated_at"])

        app = incident.application
        app.status = Application.Status.HEALTHY
        app.health_score = 96.0
        app.save(update_fields=["status", "health_score", "updated_at"])

        create_system_notification(
            category=Notification.Category.RESOLUTION,
            title=f"Incident Resolved: {incident.incident_code}",
            message=f"Safe action '{recommendation.title}' executed by {user.username} and verified.",
            incident=incident,
        )

    record_audit(
        user,
        "SAFE_REMEDIATION_EXECUTED",
        "Incident",
        incident.id,
        f"{recommendation.action_code} -> {exec_result['status']}",
        ip_address,
    )
    return {"ok": True, "message": str(exec_result["message"])}


def filter_incidents_by_period(period: str = "all"):
    qs = Incident.objects.select_related("application", "assigned_to").all()
    now = timezone.now()
    if period == "daily":
        qs = qs.filter(detected_at__gte=now - timedelta(days=1))
    elif period == "weekly":
        qs = qs.filter(detected_at__gte=now - timedelta(days=7))
    elif period == "monthly":
        qs = qs.filter(detected_at__gte=now - timedelta(days=30))
    return qs


def export_incidents_csv(period: str = "all") -> HttpResponse:
    qs = filter_incidents_by_period(period)
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="aiops_sentinel_report_{period}.csv"'
    writer = csv.writer(response)
    writer.writerow(["Incident Code", "Application", "Title", "Severity", "Status", "Priority Score", "Detected At", "Resolved At", "MTTR (min)"])
    for inc in qs:
        writer.writerow([
            inc.incident_code,
            inc.application.name,
            inc.title,
            inc.severity,
            inc.status,
            inc.priority_score,
            inc.detected_at.strftime("%Y-%m-%d %H:%M:%S"),
            inc.resolved_at.strftime("%Y-%m-%d %H:%M:%S") if inc.resolved_at else "Pending",
            inc.resolution_minutes if inc.resolution_minutes is not None else "-",
        ])
    return response


def export_incidents_excel(period: str = "all") -> HttpResponse:
    qs = filter_incidents_by_period(period)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Incident Report"
    ws.append(["Incident Code", "Application", "Title", "Severity", "Status", "Priority Score", "Detected At", "Resolved At", "MTTR (min)"])
    for inc in qs:
        ws.append([
            inc.incident_code,
            inc.application.name,
            inc.title,
            inc.severity,
            inc.status,
            inc.priority_score,
            inc.detected_at.strftime("%Y-%m-%d %H:%M:%S"),
            inc.resolved_at.strftime("%Y-%m-%d %H:%M:%S") if inc.resolved_at else "Pending",
            inc.resolution_minutes if inc.resolution_minutes is not None else "-",
        ])
    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    response = HttpResponse(
        buffer.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = f'attachment; filename="aiops_sentinel_report_{period}.xlsx"'
    return response


def export_incidents_pdf(period: str = "all") -> HttpResponse:
    qs = filter_incidents_by_period(period)[:40]
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter, rightMargin=30, leftMargin=30, topMargin=30, bottomMargin=30)
    styles = getSampleStyleSheet()
    elements = [
        Paragraph("AIOps Sentinel — Incident & Root Cause Report", styles["Title"]),
        Paragraph(f"Reporting Window: {period.upper()} | Generated UTC: {timezone.now().strftime('%Y-%m-%d %H:%M:%S')}", styles["Normal"]),
        Spacer(1, 12),
    ]

    table_data = [["Code", "Application", "Severity", "Status", "Priority", "Detected"]]
    for inc in qs:
        table_data.append([
            inc.incident_code,
            inc.application.name[:20],
            inc.severity,
            inc.status,
            f"{inc.priority_score:.1f}",
            inc.detected_at.strftime("%Y-%m-%d %H:%M"),
        ])

    if len(table_data) == 1:
        table_data.append(["No incidents", "-", "-", "-", "-", "-"])

    table = Table(table_data, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
            ]
        )
    )
    elements.append(table)
    doc.build(elements)
    buffer.seek(0)
    response = HttpResponse(buffer.getvalue(), content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="aiops_sentinel_report_{period}.pdf"'
    return response
