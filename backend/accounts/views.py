from datetime import timedelta

from django.contrib.auth import authenticate
from django.db import transaction
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from core.errors import ApiError

from .models import User
from .serializers import LoginSerializer, RegisterSerializer, UserSerializer

MAX_FAILED = 5
LOCK_MINUTES = 15


def _tokens(user):
    refresh = RefreshToken.for_user(user)
    refresh["role"] = "admin" if user.is_staff else "customer"
    return {"access": str(refresh.access_token), "refresh": str(refresh)}


class RegisterView(APIView):
    throttle_scope = "auth"

    def post(self, request):
        s = RegisterSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        user = User.objects.create_user(phone=d["phone"], password=d["password"], name=d["name"], email=d.get("email"))
        return Response({"user": UserSerializer(user).data, **_tokens(user)}, status=201)


class LoginView(APIView):
    throttle_scope = "auth"

    def post(self, request):
        s = LoginSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        phone, password = s.validated_data["phone"], s.validated_data["password"]
        locked = failed = False
        with transaction.atomic():
            user = User.objects.select_for_update().filter(phone=phone).first()
            if user and user.locked_until and user.locked_until > timezone.now():
                locked = True
            elif user and authenticate(request, phone=phone, password=password):
                user.failed_logins, user.locked_until = 0, None
                user.save(update_fields=["failed_logins", "locked_until"])
            else:
                failed = True
                if user:
                    user.failed_logins += 1
                    if user.failed_logins >= MAX_FAILED:
                        user.locked_until = timezone.now() + timedelta(minutes=LOCK_MINUTES)
                        user.failed_logins = 0
                    user.save(update_fields=["failed_logins", "locked_until"])
                else:
                    User().set_password(password)  # equalise timing for unknown numbers
        # raise only after the transaction commits, otherwise the failure counter would be rolled back
        if locked:
            raise ApiError(429, "account_locked", "Too many failed attempts. Try again later.")
        if failed:
            raise ApiError(401, "invalid_credentials", "Invalid phone or password")
        return Response({"user": UserSerializer(user).data, **_tokens(user)})


class RefreshView(APIView):
    throttle_scope = "auth"

    def post(self, request):
        token = request.data.get("refresh")
        if not isinstance(token, str):
            raise ApiError(400, "validation_error", "refresh token is required")
        try:
            old = RefreshToken(token)
            user = User.objects.get(pk=old["user_id"], is_active=True)
            old.blacklist()
        except (TokenError, User.DoesNotExist):
            raise ApiError(401, "invalid_token", "Invalid or expired refresh token") from None
        return Response(_tokens(user))


class LogoutView(APIView):
    throttle_scope = "auth"

    def post(self, request):
        token = request.data.get("refresh")
        if isinstance(token, str):
            try:
                RefreshToken(token).blacklist()
            except TokenError:
                pass
        return Response(status=204)


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(UserSerializer(request.user).data)
