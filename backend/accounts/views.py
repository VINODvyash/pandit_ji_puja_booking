from django.contrib.auth import authenticate
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.utils import get_md5_hash_password

from core.errors import ApiError

from .models import User
from .serializers import LoginSerializer, RegisterSerializer, UserSerializer


def _tokens(user):
    refresh = RefreshToken.for_user(user)
    refresh["role"] = UserSerializer().get_role(user)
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
        if User.objects.filter(phone=phone, locked_until__gt=timezone.now()).exists():
            raise ApiError(429, "account_locked", "Too many failed attempts. Try again later.")
        user = authenticate(request, phone=phone, password=password)  # counts failures, see backends.py
        if not user:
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
            if old.get(api_settings.REVOKE_TOKEN_CLAIM) != get_md5_hash_password(user.password):
                raise TokenError("password changed")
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
