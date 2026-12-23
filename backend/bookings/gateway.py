"""Razorpay REST client and signature checks. Network code only; booking rules live in payments.py."""
import hashlib
import hmac

import requests
from django.conf import settings

TIMEOUT = 15
API = "https://api.razorpay.com/v1"


class GatewayError(Exception):
    def __init__(self, message, permanent=False):
        super().__init__(message)
        self.permanent = permanent


def enabled():
    return bool(settings.PAYMENTS["KEY_ID"] and settings.PAYMENTS["KEY_SECRET"])


def _call(method, path, **kwargs):
    cfg = settings.PAYMENTS
    try:
        r = requests.request(method, API + path, auth=(cfg["KEY_ID"], cfg["KEY_SECRET"]), timeout=TIMEOUT, **kwargs)
    except requests.RequestException as exc:
        raise GatewayError(f"network error: {exc}") from exc
    if r.status_code >= 300:
        # 401 is a key problem that an operator can fix, so keep retrying; other 4xx will never succeed
        permanent = 400 <= r.status_code < 500 and r.status_code not in (401, 409, 429)
        raise GatewayError(f"Razorpay HTTP {r.status_code}: {r.text[:300]}", permanent=permanent)
    return r.json()


def create_order(amount_paise, receipt, notes):
    return _call("POST", "/orders", json={"amount": amount_paise, "currency": "INR", "receipt": receipt, "notes": notes})


def fetch_payment(payment_id):
    return _call("GET", f"/payments/{payment_id}")


def order_payments(order_ref):
    return _call("GET", f"/orders/{order_ref}/payments").get("items", [])


def capture(payment_id, amount_paise):
    return _call("POST", f"/payments/{payment_id}/capture", json={"amount": amount_paise, "currency": "INR"})


def refund(payment_id, amount_paise, idempotency_key):
    return _call("POST", f"/payments/{payment_id}/refund", json={"amount": amount_paise},
                 headers={"X-Refund-Idempotency": idempotency_key})


def _hmac_ok(secret, message, signature):
    if not secret or not isinstance(signature, str):
        return False
    expected = hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), signature.encode())


def valid_checkout_signature(order_ref, payment_id, signature):
    return _hmac_ok(settings.PAYMENTS["KEY_SECRET"], f"{order_ref}|{payment_id}".encode(), signature)


def valid_webhook_signature(raw_body, signature):
    return _hmac_ok(settings.PAYMENTS["WEBHOOK_SECRET"], raw_body, signature)
