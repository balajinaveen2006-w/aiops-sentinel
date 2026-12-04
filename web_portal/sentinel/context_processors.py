"""Global template context processors for topbar notifications and environment badges."""

from sentinel.models import Notification


def sentinel_globals(request):
    if request.user.is_authenticated:
        unread_qs = Notification.objects.filter(is_read=False).order_by("-created_at")
        return {
            "unread_notifications_count": unread_qs.count(),
            "recent_notifications": unread_qs[:5],
        }
    return {
        "unread_notifications_count": 0,
        "recent_notifications": [],
    }
