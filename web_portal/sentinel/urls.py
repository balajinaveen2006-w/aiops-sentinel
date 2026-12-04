"""URL routes for Sentinel Control Plane."""

from django.urls import path

from sentinel import views

urlpatterns = [
    path("", views.admin_dashboard_view, name="admin_dashboard"),
    path("login/", views.login_view, name="login"),
    path("register/", views.register_view, name="register"),
    path("logout/", views.logout_view, name="logout"),
    path("applications/", views.applications_view, name="applications"),
    path("applications/<int:app_id>/rotate-key/", views.rotate_api_key_view, name="rotate_api_key"),
    path("logs/", views.log_explorer_view, name="log_explorer"),
    path("incidents/", views.incidents_view, name="incidents"),
    path("ai-analysis/", views.ai_analysis_view, name="ai_analysis"),
    path("root-cause/", views.root_cause_view, name="root_cause"),
    path("resolutions/", views.resolutions_view, name="resolutions"),
    path("analytics/", views.analytics_view, name="analytics"),
    path("reports/", views.reports_view, name="reports"),
    path("profile/", views.profile_view, name="profile"),
    path("notifications/mark-read/", views.mark_notifications_read, name="mark_notifications_read"),
]
