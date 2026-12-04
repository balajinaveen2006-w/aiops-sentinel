"""Django views covering all 11 enterprise UI pages, auth, RBAC, workflows, and exports."""

from __future__ import annotations

import json
from collections import Counter

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.core.paginator import Paginator
from django.db.models import Avg, Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from sentinel.decorators import admin_required
from sentinel.forms import ApplicationForm, IncidentUpdateForm, LogUploadForm, ProfileUpdateForm, UserRegisterForm
from sentinel.models import (
    AgentExecution,
    Anomaly,
    Application,
    ApplicationLog,
    AuditLog,
    Incident,
    Notification,
    ResolutionHistory,
    ResolutionRecommendation,
    RootCauseResult,
)
from sentinel.services import (
    approve_and_execute_recommendation,
    export_incidents_csv,
    export_incidents_excel,
    export_incidents_pdf,
    filter_incidents_by_period,
    get_client_ip,
    ingest_and_analyze_logs,
    record_audit,
)


def login_view(request):
    if request.user.is_authenticated:
        return redirect("admin_dashboard")

    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            record_audit(user, "USER_LOGIN", "User", user.id, "Successful login", get_client_ip(request))
            return redirect("admin_dashboard")
        messages.error(request, "Invalid username or password.")

    return render(request, "auth/login.html")


def register_view(request):
    if request.user.is_authenticated:
        return redirect("admin_dashboard")

    form = UserRegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        record_audit(user, "USER_REGISTERED", "User", user.id, f"Registered with role {user.role}", get_client_ip(request))
        messages.success(request, "Account created successfully. Please sign in.")
        return redirect("login")

    return render(request, "auth/register.html", {"form": form})


@login_required
def logout_view(request):
    record_audit(request.user, "USER_LOGOUT", "User", request.user.id, "User logged out", get_client_ip(request))
    logout(request)
    return redirect("login")


@login_required
def admin_dashboard_view(request):
    apps = Application.objects.all()
    incidents = Incident.objects.select_related("application").all()

    total_apps = apps.count()
    total_incidents = incidents.count()
    critical_incidents = incidents.filter(severity=Incident.Severity.CRITICAL).exclude(status__in=[Incident.Status.RESOLVED, Incident.Status.CLOSED]).count()
    resolved_incidents = incidents.filter(status__in=[Incident.Status.RESOLVED, Incident.Status.CLOSED]).count()
    pending_incidents = incidents.exclude(status__in=[Incident.Status.RESOLVED, Incident.Status.CLOSED]).count()

    avg_health = round(apps.aggregate(avg=Avg("health_score"))["avg"] or 100.0, 1)

    # Trend chart data (last 7 days or by incident date)
    sev_counts = {
        "CRITICAL": incidents.filter(severity="CRITICAL").count(),
        "HIGH": incidents.filter(severity="HIGH").count(),
        "MEDIUM": incidents.filter(severity="MEDIUM").count(),
        "LOW": incidents.filter(severity="LOW").count(),
    }

    recent_logs = ApplicationLog.objects.select_related("application").all()[:8]
    recent_incidents = incidents[:6]

    # Simple day-wise counts for trend chart
    day_counter: Counter[str] = Counter()
    for inc in incidents:
        day_counter[inc.detected_at.strftime("%Y-%m-%d")] += 1
    sorted_days = sorted(day_counter.keys())[-10:]

    context = {
        "page_title": "Admin & Operations Dashboard",
        "total_apps": total_apps,
        "total_incidents": total_incidents,
        "critical_incidents": critical_incidents,
        "resolved_incidents": resolved_incidents,
        "pending_incidents": pending_incidents,
        "avg_health": avg_health,
        "applications": apps,
        "recent_incidents": recent_incidents,
        "recent_logs": recent_logs,
        "sev_counts_json": json.dumps(sev_counts),
        "trend_labels_json": json.dumps(sorted_days),
        "trend_values_json": json.dumps([day_counter[d] for d in sorted_days]),
    }
    return render(request, "dashboard/admin_dashboard.html", context)


@login_required
def applications_view(request):
    app_form = ApplicationForm()
    upload_form = LogUploadForm()

    if request.method == "POST":
        action_type = request.POST.get("action_type")
        if action_type == "create_app":
            if not request.user.is_admin_role:
                messages.error(request, "Only administrators can register new applications.")
                return redirect("applications")
            app_form = ApplicationForm(request.POST)
            if app_form.is_valid():
                app = app_form.save(commit=False)
                app.owner = request.user
                app.save()
                record_audit(request.user, "APPLICATION_REGISTERED", "Application", app.id, app.name, get_client_ip(request))
                messages.success(request, f"Application '{app.name}' registered with API key.")
                return redirect("applications")

        elif action_type == "upload_logs":
            upload_form = LogUploadForm(request.POST, request.FILES)
            if upload_form.is_valid():
                app = upload_form.cleaned_data["application"]
                lines: list[str] = []
                if upload_form.cleaned_data.get("log_file"):
                    content = upload_form.cleaned_data["log_file"].read().decode("utf-8", errors="replace")
                    lines.extend(content.splitlines())
                if upload_form.cleaned_data.get("raw_logs"):
                    lines.extend(upload_form.cleaned_data["raw_logs"].splitlines())

                result = ingest_and_analyze_logs(
                    application=app,
                    raw_lines=lines,
                    source_type="FILE_UPLOAD",
                    actor=request.user,
                )
                if result.get("incident_detected"):
                    messages.warning(
                        request,
                        f"Ingested {result['ingested_count']} logs. AI Agents detected incident {result['incident_code']}!",
                    )
                else:
                    messages.success(request, f"Ingested {result['ingested_count']} logs cleanly. System healthy.")
                return redirect("applications")

    apps = Application.objects.annotate(log_total=Count("logs"), incident_total=Count("incidents"))
    return render(
        request,
        "dashboard/applications.html",
        {
            "page_title": "Application Monitoring",
            "applications": apps,
            "app_form": app_form,
            "upload_form": upload_form,
        },
    )


@login_required
def log_explorer_view(request):
    qs = ApplicationLog.objects.select_related("application").all()
    app_id = request.GET.get("app", "").strip()
    level = request.GET.get("level", "").strip()
    q = request.GET.get("q", "").strip()

    if app_id:
        qs = qs.filter(application_id=app_id)
    if level:
        qs = qs.filter(level=level)
    if q:
        qs = qs.filter(Q(message__icontains=q) | Q(template__icontains=q) | Q(service_name__icontains=q) | Q(error_code__icontains=q))

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(request.GET.get("page"))

    top_templates = (
        qs.values("template_id", "template", "level")
        .annotate(cnt=Count("id"))
        .order_by("-cnt")[:6]
    )

    return render(
        request,
        "dashboard/log_explorer.html",
        {
            "page_title": "Intelligent Log Explorer",
            "page_obj": page_obj,
            "applications": Application.objects.all(),
            "top_templates": top_templates,
            "selected_app": app_id,
            "selected_level": level,
            "search_query": q,
        },
    )


@login_required
def incidents_view(request):
    if request.method == "POST":
        inc_id = request.POST.get("incident_id")
        incident = get_object_or_404(Incident, id=inc_id)
        form = IncidentUpdateForm(request.POST, instance=incident)
        if form.is_valid():
            updated = form.save(commit=False)
            if updated.status in {Incident.Status.RESOLVED, Incident.Status.CLOSED} and not updated.resolved_at:
                updated.resolved_at = timezone.now()
            updated.save()
            record_audit(
                request.user,
                "INCIDENT_UPDATED",
                "Incident",
                incident.id,
                f"status={updated.status}, severity={updated.severity}",
                get_client_ip(request),
            )
            messages.success(request, f"Incident {incident.incident_code} updated.")
            return redirect("incidents")

    qs = Incident.objects.select_related("application", "assigned_to").all()
    severity = request.GET.get("severity", "").strip()
    status = request.GET.get("status", "").strip()
    q = request.GET.get("q", "").strip()

    if severity:
        qs = qs.filter(severity=severity)
    if status:
        qs = qs.filter(status=status)
    if q:
        qs = qs.filter(Q(incident_code__icontains=q) | Q(title__icontains=q) | Q(application__name__icontains=q))

    paginator = Paginator(qs, 15)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "dashboard/incidents.html",
        {
            "page_title": "Incident Management",
            "page_obj": page_obj,
            "update_form": IncidentUpdateForm(),
            "selected_severity": severity,
            "selected_status": status,
            "search_query": q,
        },
    )


@login_required
def ai_analysis_view(request):
    if request.method == "POST":
        app_id = request.POST.get("application_id")
        app = get_object_or_404(Application, id=app_id)
        recent_logs = list(app.logs.order_by("-timestamp")[:100])
        if not recent_logs:
            messages.warning(request, f"No logs found for {app.name}. Upload or ingest logs first.")
            return redirect("ai_analysis")

        raw_lines = [l.raw_line for l in reversed(recent_logs)]
        result = ingest_and_analyze_logs(app, raw_lines, source_type="REPLAY_ANALYSIS", actor=request.user)
        messages.success(request, f"7-Agent LangGraph execution completed (Run ID: {result.get('run_id')}).")
        return redirect("ai_analysis")

    executions = AgentExecution.objects.select_related("application", "incident").all()[:70]
    anomalies = Anomaly.objects.select_related("application", "incident").all()[:20]

    return render(
        request,
        "dashboard/ai_analysis.html",
        {
            "page_title": "Multi-Agent AI & Anomaly Analysis",
            "applications": Application.objects.all(),
            "executions": executions,
            "anomalies": anomalies,
        },
    )


@login_required
def root_cause_view(request):
    inc_id = request.GET.get("incident_id", "").strip()
    incidents = Incident.objects.select_related("application").all()
    selected_incident = incidents.filter(id=inc_id).first() if inc_id else incidents.first()

    candidates = (
        RootCauseResult.objects.filter(incident=selected_incident).order_by("rank")
        if selected_incident
        else RootCauseResult.objects.none()
    )

    return render(
        request,
        "dashboard/root_cause.html",
        {
            "page_title": "Root Cause Analysis (WTC-IPRCR)",
            "incidents": incidents,
            "selected_incident": selected_incident,
            "candidates": candidates,
        },
    )


@login_required
def resolutions_view(request):
    if request.method == "POST":
        rec_id = request.POST.get("recommendation_id")
        rec = get_object_or_404(ResolutionRecommendation, id=rec_id)
        decision = request.POST.get("decision", "")
        comments = request.POST.get("comments", "").strip()
        execute_now = request.POST.get("execute_now") == "true"

        if not request.user.is_admin_role:
            messages.error(request, "Only administrators can approve or execute resolution actions.")
            return redirect("resolutions")

        res = approve_and_execute_recommendation(
            recommendation=rec,
            user=request.user,
            decision=decision,
            comments=comments,
            execute_now=execute_now,
            ip_address=get_client_ip(request),
        )
        if res["ok"]:
            messages.success(request, res["message"])
        else:
            messages.error(request, res["message"])
        return redirect("resolutions")

    recommendations = ResolutionRecommendation.objects.select_related("incident", "incident__application").all()
    history = ResolutionHistory.objects.select_related("incident", "executed_by").all()[:20]

    return render(
        request,
        "dashboard/resolutions.html",
        {
            "page_title": "Resolution Recommendations & Safe Approval",
            "recommendations": recommendations,
            "history": history,
        },
    )


@login_required
def analytics_view(request):
    incidents = Incident.objects.select_related("application").all()
    apps = Application.objects.all()
    logs = ApplicationLog.objects.all()
    rcas = RootCauseResult.objects.filter(rank=1)

    sev_dist = {s: incidents.filter(severity=s).count() for s in ["CRITICAL", "HIGH", "MEDIUM", "LOW"]}
    lvl_dist = {l: logs.filter(level=l).count() for l in ["INFO", "WARNING", "ERROR", "CRITICAL"]}

    cause_counter: Counter[str] = Counter(r.probable_cause_category for r in rcas)
    mttr_values = [inc.resolution_minutes for inc in incidents if inc.resolution_minutes is not None]
    avg_mttr = round(sum(mttr_values) / len(mttr_values), 2) if mttr_values else 0.0

    context = {
        "page_title": "Operational Analytics",
        "avg_mttr": avg_mttr,
        "resolved_count": len(mttr_values),
        "sev_dist_json": json.dumps(sev_dist),
        "lvl_dist_json": json.dumps(lvl_dist),
        "app_names_json": json.dumps([a.name for a in apps]),
        "app_health_json": json.dumps([a.health_score for a in apps]),
        "rca_labels_json": json.dumps(list(cause_counter.keys())),
        "rca_values_json": json.dumps(list(cause_counter.values())),
    }
    return render(request, "dashboard/analytics.html", context)


@login_required
def reports_view(request):
    period = request.GET.get("period", "all").lower()
    export_fmt = request.GET.get("export", "").lower()

    if export_fmt == "csv":
        record_audit(request.user, "EXPORT_CSV_REPORT", "Report", period, ip_address=get_client_ip(request))
        return export_incidents_csv(period)
    if export_fmt == "excel":
        record_audit(request.user, "EXPORT_EXCEL_REPORT", "Report", period, ip_address=get_client_ip(request))
        return export_incidents_excel(period)
    if export_fmt == "pdf":
        record_audit(request.user, "EXPORT_PDF_REPORT", "Report", period, ip_address=get_client_ip(request))
        return export_incidents_pdf(period)

    incidents = filter_incidents_by_period(period)
    return render(
        request,
        "dashboard/reports.html",
        {
            "page_title": "Incident Reports & Exports",
            "incidents": incidents[:50],
            "selected_period": period,
        },
    )


@login_required
def profile_view(request):
    profile_form = ProfileUpdateForm(instance=request.user)
    pwd_form = PasswordChangeForm(request.user)

    if request.method == "POST":
        action = request.POST.get("action_type")
        if action == "update_profile":
            profile_form = ProfileUpdateForm(request.POST, instance=request.user)
            if profile_form.is_valid():
                profile_form.save()
                record_audit(request.user, "PROFILE_UPDATED", "User", request.user.id, ip_address=get_client_ip(request))
                messages.success(request, "Profile updated successfully.")
                return redirect("profile")
        elif action == "change_password":
            pwd_form = PasswordChangeForm(request.user, request.POST)
            if pwd_form.is_valid():
                user = pwd_form.save()
                update_session_auth_hash(request, user)
                record_audit(user, "PASSWORD_CHANGED", "User", user.id, ip_address=get_client_ip(request))
                messages.success(request, "Password changed securely.")
                return redirect("profile")

    audit_logs = AuditLog.objects.all()[:20] if request.user.is_admin_role else AuditLog.objects.filter(actor=request.user)[:20]
    return render(
        request,
        "dashboard/profile.html",
        {
            "page_title": "Profile & Security Settings",
            "profile_form": profile_form,
            "pwd_form": pwd_form,
            "audit_logs": audit_logs,
        },
    )


@login_required
@require_POST
def mark_notifications_read(request):
    Notification.objects.filter(is_read=False).update(is_read=True)
    return JsonResponse({"status": "ok"})


@login_required
@admin_required
def rotate_api_key_view(request, app_id: int):
    from sentinel.models import generate_api_key

    app = get_object_or_404(Application, id=app_id)
    app.api_key = generate_api_key()
    app.save(update_fields=["api_key", "updated_at"])
    record_audit(request.user, "API_KEY_ROTATED", "Application", app.id, app.name, get_client_ip(request))
    messages.success(request, f"Rotated API key for {app.name}.")
    return redirect("applications")
