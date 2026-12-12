from datetime import UTC, datetime, timedelta

import pytest
from django.core.cache import cache
from django.core.management import call_command
from rest_framework.test import APIClient

from accounts.models import User
from bookings import captcha
from core import mongo, outbox, search


@pytest.fixture(autouse=True)
def _clean(db, monkeypatch):
    mongo.reset_for_tests()
    call_command("seed")
    cache.clear()
    monkeypatch.setattr(search, "enabled", lambda: False)
    yield
    mongo.reset_for_tests()


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def customer(db):
    return User.objects.create_user("9811111111", "Str0ng#Pass1", name="Asha")


@pytest.fixture
def admin(db):
    return User.objects.create_superuser("9822222222", "Adm1n#Pass99", name="Boss")


def auth(user):
    c = APIClient()
    from rest_framework_simplejwt.tokens import RefreshToken
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(user).access_token}")
    return c


@pytest.fixture
def user_api(customer):
    return auth(customer)


@pytest.fixture
def admin_api(admin):
    return auth(admin)


def future_date(days=3):
    from core.timeutil import today_ist
    return (today_ist() + timedelta(days=days)).isoformat()


def payload(slug="satyanarayan-katha", date=None, time="10:00", **over):
    body = {
        "puja": slug, "package": "basic", "add_ons": [], "date": date or future_date(), "time": time,
        "customer": {"name": "Asha Verma", "phone": "98765 00001", "email": "asha@example.com"},
        "address": {"line1": "12 MG Road", "city": "Jaipur", "state": "Rajasthan", "pincode": "302001",
                    "lat": "26.912400", "lng": "75.787300"},
    }
    body.update(over)
    return body


def new_captcha():
    cid, text, _ = captcha.issue()
    return {"captcha_id": cid, "captcha_answer": text}


def book(api, with_captcha=True, **over):
    body = payload(**over)
    if with_captcha and "captcha_id" not in body:
        body.update(new_captcha())
    return api.post("/api/v1/bookings", body, format="json")


def drain():
    """Deliver queued outbox jobs (history, whatsapp) the way the worker would."""
    return outbox.process(100)


NOW = lambda: datetime.now(UTC)  # noqa: E731
