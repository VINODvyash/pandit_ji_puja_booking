from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from core.phone import normalize_phone

from .models import User


class PhoneField(serializers.CharField):
    def to_internal_value(self, data):
        value = normalize_phone(super().to_internal_value(data))
        if not value:
            raise serializers.ValidationError("Enter a valid phone number")
        return value


class RegisterSerializer(serializers.Serializer):
    name = serializers.CharField(min_length=2, max_length=80)
    phone = PhoneField(max_length=20)
    email = serializers.EmailField(required=False, allow_null=True)
    password = serializers.CharField(write_only=True, max_length=128)

    def validate_phone(self, v):
        if User.objects.filter(phone=v).exists():
            raise serializers.ValidationError("An account with this phone already exists")
        return v

    def validate_email(self, v):
        if v and User.objects.filter(email__iexact=v).exists():
            raise serializers.ValidationError("An account with this email already exists")
        return v.lower() if v else None

    def validate_password(self, v):
        validate_password(v)
        return v


class LoginSerializer(serializers.Serializer):
    phone = PhoneField(max_length=20)
    password = serializers.CharField(max_length=128)


class UserSerializer(serializers.ModelSerializer):
    role = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "name", "phone", "email", "role"]

    def get_role(self, u):
        if u.is_staff:
            return "admin"
        profile = getattr(u, "pandit_profile", None)
        return "pandit" if profile and profile.active else "customer"
