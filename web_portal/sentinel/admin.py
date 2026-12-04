from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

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


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "email", "role", "department", "is_active")
    fieldsets = BaseUserAdmin.fieldsets + (("AIOps Role", {"fields": ("role", "department", "phone", "receive_email_alerts")}),)


admin.site.register(Application)
admin.site.register(ApplicationLog)
admin.site.register(Incident)
admin.site.register(Anomaly)
admin.site.register(AgentExecution)
admin.site.register(RootCauseResult)
admin.site.register(ResolutionRecommendation)
admin.site.register(ResolutionApproval)
admin.site.register(ResolutionHistory)
admin.site.register(Notification)
admin.site.register(AuditLog)
