from django.contrib.auth import authenticate
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.exceptions import APIException
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from accounts.serializers import LoginSerializer, UserSerializer


class InvalidCredentials(APIException):
    """401 for login. A plain APIException (not AuthenticationFailed) so DRF does
    not downgrade it to 403 when the login view has no authenticators."""

    status_code = status.HTTP_401_UNAUTHORIZED
    default_detail = "Invalid credentials or inactive account."
    default_code = "invalid_credentials"


class LoginView(APIView):
    """POST {username, password} -> {token, user}. Scoped-throttled to 60/min."""

    authentication_classes = []
    permission_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = authenticate(
            request,
            username=serializer.validated_data["username"],
            password=serializer.validated_data["password"],
        )
        # authenticate() returns None for both bad credentials and inactive
        # users; we deliberately give one generic message for both.
        if user is None:
            raise InvalidCredentials()
        token, _ = Token.objects.get_or_create(user=user)
        return Response({"token": token.key, "user": UserSerializer(user).data})


class LogoutView(APIView):
    """Delete the caller's token."""

    def post(self, request):
        Token.objects.filter(user=request.user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(UserSerializer(request.user).data)
