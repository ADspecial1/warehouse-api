from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from accounts.models import User


class UserSerializer(serializers.ModelSerializer):
    """Public shape of a user as returned by login / me / user admin."""

    class Meta:
        model = User
        fields = ["id", "username", "role", "is_active"]
        read_only_fields = fields


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(style={"input_type": "password"}, trim_whitespace=False)


# Roles an admin is allowed to create / assign.
ASSIGNABLE_ROLES = [User.Role.AUDITOR, User.Role.TECHNICIAN]


def validate_password_strength(password):
    """Django validators (min length 12 via settings) plus a no-whitespace rule."""
    if any(ch.isspace() for ch in password):
        raise serializers.ValidationError("Password must not contain whitespace.")
    try:
        validate_password(password)
    except DjangoValidationError as exc:
        raise serializers.ValidationError(list(exc.messages))


class UserCreateSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True)
    role = serializers.ChoiceField(choices=ASSIGNABLE_ROLES)

    class Meta:
        model = User
        fields = ["id", "username", "role", "password", "is_active"]
        read_only_fields = ["id", "is_active"]

    def validate_username(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Username is required.")
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("A user with that username already exists.")
        return value

    def validate_password(self, value):
        validate_password_strength(value)
        return value

    def create(self, validated_data):
        user = User(
            username=validated_data["username"],
            role=validated_data["role"],
            is_active=True,
        )
        user.set_password(validated_data["password"])
        user.save()
        return user


class UserUpdateSerializer(serializers.Serializer):
    """PATCH body: change role and/or is_active. Role limited to assignable set."""

    role = serializers.ChoiceField(choices=ASSIGNABLE_ROLES, required=False)
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("Provide 'role' and/or 'is_active'.")
        return attrs


class SetPasswordSerializer(serializers.Serializer):
    password = serializers.CharField()

    def validate_password(self, value):
        validate_password_strength(value)
        return value
