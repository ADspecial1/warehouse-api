"""Admin-only user management endpoints."""

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from accounts.permissions import IsAdmin
from accounts.serializers import (
    SetPasswordSerializer,
    UserCreateSerializer,
    UserSerializer,
    UserUpdateSerializer,
)


def _guard_target(actor, target):
    """Admins may not modify themselves or other admins (prevents lockout)."""
    if target.pk == actor.pk or target.role == User.Role.ADMIN:
        raise PermissionDenied(
            "Admins cannot modify or deactivate themselves or other admins.",
            code="admin_protected",
        )


class UserListCreateView(APIView):
    permission_classes = [IsAdmin]

    def get(self, request):
        users = User.objects.order_by("username")
        return Response(UserSerializer(users, many=True).data)

    def post(self, request):
        serializer = UserCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


class UserDetailView(APIView):
    permission_classes = [IsAdmin]

    def patch(self, request, pk):
        target = get_object_or_404(User, pk=pk)
        _guard_target(request.user, target)
        serializer = UserUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if "role" in data:
            target.role = data["role"]
        if "is_active" in data:
            target.is_active = data["is_active"]
        target.save()
        # "Remove access" = deactivate + drop tokens so existing sessions die.
        if data.get("is_active") is False:
            Token.objects.filter(user=target).delete()
        return Response(UserSerializer(target).data)


class UserSetPasswordView(APIView):
    permission_classes = [IsAdmin]

    def post(self, request, pk):
        target = get_object_or_404(User, pk=pk)
        _guard_target(request.user, target)
        serializer = SetPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        target.set_password(serializer.validated_data["password"])
        target.save(update_fields=["password"])
        return Response(status=status.HTTP_204_NO_CONTENT)
