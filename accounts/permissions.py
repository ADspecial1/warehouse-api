from rest_framework.permissions import BasePermission

from accounts.models import User


def _role(request):
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return None
    return getattr(user, "role", None)


class IsAdmin(BasePermission):
    def has_permission(self, request, view):
        return _role(request) == User.Role.ADMIN


class IsAuditorOrAdmin(BasePermission):
    def has_permission(self, request, view):
        return _role(request) in (User.Role.AUDITOR, User.Role.ADMIN)


class IsTechnicianOrAdmin(BasePermission):
    def has_permission(self, request, view):
        return _role(request) in (User.Role.TECHNICIAN, User.Role.ADMIN)
