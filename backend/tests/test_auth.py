from rest_framework.test import APIClient

from accounts.models import User

REG = {"name": "Ravi", "phone": "98765 43210", "password": "Str0ng#Pass1"}


def test_register_login_me_refresh_logout(api):
    r = api.post("/api/v1/auth/register", REG, format="json")
    assert r.status_code == 201 and r.data["user"]["phone"] == "+919876543210"
    assert r.data["user"]["role"] == "customer"
    r = api.post("/api/v1/auth/login", {"phone": "9876543210", "password": REG["password"]}, format="json")
    assert r.status_code == 200
    me = APIClient()
    me.credentials(HTTP_AUTHORIZATION=f"Bearer {r.data['access']}")
    assert me.get("/api/v1/auth/me").data["name"] == "Ravi"
    r2 = api.post("/api/v1/auth/refresh", {"refresh": r.data["refresh"]}, format="json")
    assert r2.status_code == 200 and r2.data["refresh"] != r.data["refresh"]
    # the old refresh token is dead after rotation
    assert api.post("/api/v1/auth/refresh", {"refresh": r.data["refresh"]}, format="json").status_code == 401
    assert api.post("/api/v1/auth/logout", {"refresh": r2.data["refresh"]}, format="json").status_code == 204
    assert api.post("/api/v1/auth/refresh", {"refresh": r2.data["refresh"]}, format="json").status_code == 401


def test_me_requires_token(api):
    assert api.get("/api/v1/auth/me").status_code == 401
    api.credentials(HTTP_AUTHORIZATION="Bearer garbage")
    assert api.get("/api/v1/auth/me").status_code == 401


def test_register_validation(api, customer):
    assert api.post("/api/v1/auth/register", {**REG, "phone": "12345"}, format="json").status_code == 400
    assert api.post("/api/v1/auth/register", {**REG, "password": "123"}, format="json").status_code == 400
    dup = api.post("/api/v1/auth/register", {**REG, "phone": "9811111111"}, format="json")
    assert dup.status_code == 400 and dup.data["error"]["code"] == "validation_error"


def test_wrong_password_and_lockout(api, customer):
    for _ in range(5):
        r = api.post("/api/v1/auth/login", {"phone": customer.phone, "password": "nope"}, format="json")
        assert r.status_code == 401
    r = api.post("/api/v1/auth/login", {"phone": customer.phone, "password": "Str0ng#Pass1"}, format="json")
    assert r.status_code == 429 and r.data["error"]["code"] == "account_locked"
    User.objects.filter(pk=customer.pk).update(locked_until=None)
    assert api.post("/api/v1/auth/login", {"phone": customer.phone, "password": "Str0ng#Pass1"}, format="json").status_code == 200


def test_unknown_user_gets_same_error(api):
    r = api.post("/api/v1/auth/login", {"phone": "9000099999", "password": "whatever1"}, format="json")
    assert r.status_code == 401 and r.data["error"]["code"] == "invalid_credentials"


def test_customer_cannot_use_admin_api(user_api, api):
    assert user_api.get("/api/v1/admin/stats").status_code == 403
    assert api.get("/api/v1/admin/stats").status_code == 401
