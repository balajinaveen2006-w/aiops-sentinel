"""RBAC permission decorators for AIOps Sentinel."""

from functools import wraps
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect


def admin_required(view_func):
    """Restrict access to users with ADMIN role (or Django superusers)."""

    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not getattr(request.user, "is_admin_role", False):
            messages.error(request, "Administrator privileges are required for that action.")
            return redirect("admin_dashboard")
        return view_func(request, *args, **kwargs)

    return _wrapped
