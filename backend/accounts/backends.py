from datetime import timedelta

from django.contrib.auth.backends import ModelBackend
from django.db import transaction
from django.utils import timezone

from .models import User

MAX_FAILED = 5
LOCK_MINUTES = 15


class LockoutBackend(ModelBackend):
    """Password login that locks the account for 15 minutes after 5 wrong passwords."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        phone = kwargs.get(User.USERNAME_FIELD, username)
        if phone is None or password is None:
            return None
        with transaction.atomic():
            user = User.objects.select_for_update().filter(phone=phone).first()
            if user is None:
                User().set_password(password)  # equalise timing for unknown numbers
                return None
            if user.locked_until and user.locked_until > timezone.now():
                return None
            if user.check_password(password) and self.user_can_authenticate(user):
                user.failed_logins, user.locked_until = 0, None
                user.save(update_fields=["failed_logins", "locked_until"])
                return user
            user.failed_logins += 1
            if user.failed_logins >= MAX_FAILED:
                user.locked_until = timezone.now() + timedelta(minutes=LOCK_MINUTES)
                user.failed_logins = 0
            user.save(update_fields=["failed_logins", "locked_until"])
        return None
