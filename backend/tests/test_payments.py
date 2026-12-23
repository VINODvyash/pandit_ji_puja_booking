"""Online payments, refunds and multiple Pandits. Razorpay is replaced by an in-memory fake; signatures are real."""
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta

import pytest

from bookings import gateway, payments, services
from bookings.models import Booking, GatewayOrder, Payment, SlotLock
from config.production_check import problems
from core import backup, outbox
from core.models import OutboxEvent
from pandits.models import Pandit

from .conftest import book, future_date

KEY_SECRET, HOOK_SECRET = "test_key_secret", "test_hook_secret"


class FakeRazorpay:
    def __init__(self):
        self.orders, self.payments, self.refunds, self.fail_refund = {}, {}, {}, None

    def create_order(self, amount_paise, receipt, notes):
        oid = f"order_{len(self.orders) + 1:014d}"
        self.orders[oid] = amount_paise
        return {"id": oid}

    def pay(self, order_ref, status="captured", amount=None):
        pid = f"pay_{len(self.payments) + 1:014d}"
        self.payments[pid] = {"id": pid, "order_id": order_ref, "currency": "INR", "status": status,
                              "amount": amount or self.orders[order_ref]}
        return pid

    def fetch_payment(self, pid):
        return dict(self.payments[pid])

    def order_payments(self, order_ref):
        return [dict(p) for p in self.payments.values() if p["order_id"] == order_ref]

    def capture(self, pid, amount_paise):
        self.payments[pid]["status"] = "captured"
        return dict(self.payments[pid])

    def refund(self, pid, amount_paise, idempotency_key):
        if self.fail_refund:
            raise self.fail_refund
        return self.refunds.setdefault(idempotency_key, {"id": f"rfnd_{len(self.refunds) + 1}", "status": "processed"})


@pytest.fixture
def rzp(settings, monkeypatch):
    settings.PAYMENTS = {"KEY_ID": "rzp_test_x", "KEY_SECRET": KEY_SECRET, "WEBHOOK_SECRET": HOOK_SECRET,
                         "BUSINESS_NAME": "Shop", "MANUAL_UPI": False}
    fake = FakeRazorpay()
    for name in ("create_order", "fetch_payment", "order_payments", "capture", "refund"):
        monkeypatch.setattr(gateway, name, getattr(fake, name))
    return fake


def sign(secret, message):
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def tok(r):
    return {"HTTP_X_BOOKING_TOKEN": r.data["access_token"]}


def checkout(api, r, kind="advance"):
    return api.post(f"/api/v1/bookings/{r.data['order_id']}/checkout", {"kind": kind}, format="json", **tok(r))


def verify(api, r, order_ref, pid, signature=None):
    body = {"razorpay_order_id": order_ref, "razorpay_payment_id": pid,
            "razorpay_signature": signature or sign(KEY_SECRET, f"{order_ref}|{pid}".encode())}
    return api.post(f"/api/v1/bookings/{r.data['order_id']}/checkout/verify", body, format="json", **tok(r))


def webhook(api, event, signature=None, **entity):
    kind = event.split(".")[0]
    raw = json.dumps({"event": event, "payload": {kind: {"entity": entity}}}).encode()
    return api.post("/api/v1/payments/razorpay/webhook", raw, content_type="application/json",
                    HTTP_X_RAZORPAY_SIGNATURE=signature or sign(HOOK_SECRET, raw))


def paid_booking(api, rzp, **over):
    r = book(api, **over)
    order = checkout(api, r).data["razorpay_order_id"]
    pid = rzp.pay(order)
    assert verify(api, r, order, pid).data["status"] == "confirmed"
    return r, order, pid


def booking(r):
    return Booking.objects.get(order_id=r.data["order_id"])


def expire(r):
    past = datetime.now(UTC) - timedelta(minutes=1)
    Booking.objects.filter(order_id=r.data["order_id"]).update(hold_expires_at=past)
    SlotLock.objects.filter(booking__order_id=r.data["order_id"]).update(expires_at=past)
    services.expire_stale()


# ---------------------------------------------------------------- checkout
def test_online_advance_and_balance(api, rzp):
    r = book(api)
    c = checkout(api, r).data
    assert c["amount"] == 63000 and c["key_id"] == "rzp_test_x" and 0 < c["timeout_seconds"] <= 1800
    assert checkout(api, r).data["razorpay_order_id"] == c["razorpay_order_id"]  # reused
    pid = rzp.pay(c["razorpay_order_id"])
    d = verify(api, r, c["razorpay_order_id"], pid).data
    assert d["status"] == "confirmed" and d["pricing"]["paid_amount"] == 630 and d["pandit"]["phone"]
    assert SlotLock.objects.filter(booking=booking(r), expires_at__isnull=False).count() == 0
    bal = checkout(api, r, "balance").data
    assert bal["amount"] == 147000
    d = verify(api, r, bal["razorpay_order_id"], rzp.pay(bal["razorpay_order_id"])).data
    assert d["pricing"]["due_amount"] == 0
    assert checkout(api, r, "balance").status_code == 409


def test_authorized_payment_is_captured(api, rzp):
    r = book(api)
    order = checkout(api, r).data["razorpay_order_id"]
    assert verify(api, r, order, rzp.pay(order, status="authorized")).data["status"] == "confirmed"


def test_forged_or_mismatched_payments_are_refused(api, rzp):
    r = book(api)
    order = checkout(api, r).data["razorpay_order_id"]
    pid = rzp.pay(order)
    assert verify(api, r, order, pid, "0" * 64).status_code == 400
    assert webhook(api, "payment.captured", "0" * 64, **rzp.payments[pid]).status_code == 400
    cheap = rzp.pay(order, amount=100)
    assert verify(api, r, order, cheap).status_code == 202
    assert booking(r).status == "pending_payment" and not Payment.objects.exists()
    other = book(api, date=future_date(8))
    assert verify(api, other, order, pid).status_code == 400  # someone else's order


def test_manual_upi_is_off_when_gateway_is_on(api, rzp):
    r = book(api)
    assert api.get(f"/api/v1/bookings/{r.data['order_id']}/payment-info", **tok(r)).status_code == 409
    res = api.post(f"/api/v1/bookings/{r.data['order_id']}/payments", {"utr": "FAKE12345678"}, format="json", **tok(r))
    assert res.status_code == 409 and booking(r).status == "pending_payment"


def test_checkout_unavailable_without_keys(api):
    r = book(api)
    assert checkout(api, r).data["error"]["code"] == "online_payment_disabled"
    assert webhook(api, "payment.captured", "0" * 64).status_code == 400


# ---------------------------------------------------------------- webhook and reconcile
def test_webhook_confirms_and_repeats_are_harmless(api, rzp):
    r = book(api)
    order = checkout(api, r).data["razorpay_order_id"]
    pid = rzp.pay(order)
    for event in ("payment.captured", "order.paid", "payment.captured"):
        body = {"payment": {"entity": rzp.payments[pid]}}
        raw = json.dumps({"event": event, "payload": body}).encode()
        res = api.post("/api/v1/payments/razorpay/webhook", raw, content_type="application/json",
                       HTTP_X_RAZORPAY_SIGNATURE=sign(HOOK_SECRET, raw))
        assert res.status_code == 200
    assert verify(api, r, order, pid).status_code == 200
    b = booking(r)
    assert b.status == "confirmed" and b.paid_amount == 630 and b.payments.count() == 1


def test_reconcile_recovers_a_lost_payment(api, rzp):
    r = book(api)
    order = checkout(api, r).data["razorpay_order_id"]
    rzp.pay(order)  # browser closed, webhook lost
    assert payments.reconcile(datetime.now(UTC) + timedelta(minutes=2)) == 1
    assert booking(r).status == "confirmed"


def test_late_payment_revives_if_slot_free(api, rzp):
    r = book(api)
    order = checkout(api, r).data["razorpay_order_id"]
    expire(r)
    assert booking(r).status == "expired"
    assert verify(api, r, order, rzp.pay(order)).data["status"] == "confirmed"
    assert SlotLock.objects.filter(booking=booking(r)).exists()


def test_late_payment_is_refunded_if_slot_taken(api, rzp):
    r = book(api)
    order = checkout(api, r).data["razorpay_order_id"]
    expire(r)
    assert book(api).status_code == 201  # someone else takes the time
    verify(api, r, order, rzp.pay(order))
    outbox.process(50)
    p = Payment.objects.get()
    assert booking(r).status == "expired" and p.refund_status == "processed" and len(rzp.refunds) == 1


# ---------------------------------------------------------------- refunds
def test_cancel_refunds_automatically_once(api, rzp, admin_api):
    r, _, pid = paid_booking(api, rzp)
    d = api.post(f"/api/v1/bookings/{r.data['order_id']}/cancel", {}, format="json", **tok(r)).data
    assert d["refund_due"] and d["payments"][0]["refund_status"] == "pending"
    outbox.process(50)
    outbox.process(50)
    assert Payment.objects.get().refund_status == "processed" and len(rzp.refunds) == 1
    assert admin_api.get("/api/v1/admin/stats").data["collected_amount"] == 0


def test_admin_can_cancel_without_refund(api, rzp, admin_api):
    r, _, _ = paid_booking(api, rzp)
    d = admin_api.post(f"/api/v1/bookings/{r.data['order_id']}/cancel", {"refund": False}, format="json").data
    assert not d["refund_due"] and d["payments"][0]["refund_status"] == ""


def test_failed_refund_is_flagged_and_can_be_retried(api, rzp, admin_api):
    r, _, pid = paid_booking(api, rzp)
    rzp.fail_refund = gateway.GatewayError("insufficient balance", permanent=True)
    api.post(f"/api/v1/bookings/{r.data['order_id']}/cancel", {}, format="json", **tok(r))
    outbox.process(50)
    p = Payment.objects.get()
    assert p.refund_status == "failed"
    assert admin_api.get("/api/v1/admin/stats").data["refunds_needing_attention"] == 1
    rzp.fail_refund = None
    assert admin_api.post(f"/api/v1/admin/payments/{p.pk}/refund").status_code == 200
    outbox.process(50)
    assert Payment.objects.get().refund_status == "processed"


def test_temporary_refund_error_is_retried(api, rzp):
    r, _, _ = paid_booking(api, rzp)
    rzp.fail_refund = gateway.GatewayError("timeout")
    api.post(f"/api/v1/bookings/{r.data['order_id']}/cancel", {}, format="json", **tok(r))
    outbox.process(50)
    job = OutboxEvent.objects.get(kind="refund")
    assert job.status == "pending" and job.attempts == 1 and Payment.objects.get().refund_status == "pending"


def test_refund_webhook(api, rzp):
    r, _, pid = paid_booking(api, rzp)
    api.post(f"/api/v1/bookings/{r.data['order_id']}/cancel", {}, format="json", **tok(r))
    assert webhook(api, "refund.processed", id="rfnd_9", payment_id=pid, amount=63000).status_code == 200
    assert Payment.objects.get().refund_status == "processed"
    outbox.process(50)  # the queued job now has nothing to do
    assert not rzp.refunds


# ---------------------------------------------------------------- Pandits
@pytest.fixture
def second(db):
    return Pandit.objects.create(name="Sharma Ji", phone="+919811100000", expertise=["satyanarayan-katha"])


def test_two_pandits_can_be_booked_at_the_same_time(api, second):
    first, other, full = book(api), book(api), book(api)
    assert first.status_code == 201 and other.status_code == 201 and full.status_code == 409
    assert first.data["pandit"]["id"] != other.data["pandit"]["id"]
    assert "phone" not in first.data["pandit"]  # not until paid


def test_choosing_a_pandit_and_expertise(api, second):
    r = book(api, pandit=second.pk)
    assert r.data["pandit"] == {"id": second.pk, "name": "Sharma Ji"}
    assert book(api, pandit=second.pk).data["error"]["code"] == "slot_taken"
    assert book(api, slug="rudrabhishek", pandit=second.pk).data["error"]["code"] == "invalid_pandit"
    listed = api.get("/api/v1/pandits?puja=satyanarayan-katha").data["results"]
    assert len(listed) == 2 and all("phone" not in p for p in listed)
    url = f"/api/v1/pujas/satyanarayan-katha/slots?date={future_date()}"
    assert {s["time"]: s for s in api.get(url).data["slots"]}["10:00"]["available"]
    assert not {s["time"]: s for s in api.get(f"{url}&pandit={second.pk}").data["slots"]}["10:00"]["available"]


def test_leave_for_one_pandit_and_for_everyone(api, admin_api, second):
    d = future_date()
    body = {"date_from": d, "date_to": d, "pandit_id": second.pk}
    assert admin_api.post("/api/v1/admin/blocks", body, format="json").status_code == 201
    assert book(api, pandit=second.pk).status_code == 409
    assert book(api).status_code == 201  # the other one is free
    admin_api.delete(f"/api/v1/admin/blocks?date_from={d}&date_to={d}&pandit_id={second.pk}")
    admin_api.post("/api/v1/admin/blocks", {"date_from": d, "date_to": d}, format="json")
    assert book(api, pandit=second.pk, time="15:00").status_code == 409


def test_admin_manages_and_reassigns_pandits(api, admin_api, user_api, second):
    assert user_api.get("/api/v1/admin/pandits").status_code == 403
    new = {"name": "Mishra Ji", "phone": "9800000001", "expertise": ["griha-pravesh"]}
    assert admin_api.post("/api/v1/admin/pandits", new, format="json").status_code == 201
    assert admin_api.post("/api/v1/admin/pandits", new, format="json").status_code == 400  # same phone
    assert admin_api.post("/api/v1/admin/pandits", {**new, "phone": "9800000002", "expertise": ["nope"]},
                          format="json").status_code == 400
    r = book(api, pandit=second.pk)
    first = Pandit.objects.exclude(pk=second.pk).get(expertise__contains=["rudrabhishek"])
    url = f"/api/v1/admin/bookings/{r.data['order_id']}/assign"
    assert admin_api.post(url, {"pandit_id": first.pk}, format="json").data["pandit"]["id"] == first.pk
    assert not SlotLock.objects.filter(pandit=second).exists()
    assert book(api, pandit=second.pk).status_code == 201
    busy = admin_api.post(url, {"pandit_id": second.pk}, format="json")
    assert busy.status_code == 409 and SlotLock.objects.filter(booking=booking(r), pandit=first).exists()
    assert admin_api.patch(f"/api/v1/admin/pandits/{second.pk}", {"active": False}, format="json").status_code == 200
    assert len(api.get("/api/v1/pandits?puja=satyanarayan-katha").data["results"]) == 1


# ---------------------------------------------------------------- operations
def test_backup_restore_keeps_pandits_and_gateway_orders(api, rzp):
    r, order, _ = paid_booking(api, rzp)
    meta = backup.create_backup()
    Booking.objects.all().delete()
    Pandit.objects.all().delete()
    backup.restore_backup(meta["backup_id"])
    assert booking(r).pandit and GatewayOrder.objects.get().order_ref == order


def test_django_admin_login_locks_out(client, admin):
    for _ in range(5):
        client.post("/admin/login/", {"username": admin.phone, "password": "wrong"})
    assert not client.login(username=admin.phone, password="Adm1n#Pass99")


def test_production_check():
    good = {"SECRET_KEY": "x" * 50, "ALLOWED_HOSTS": "shop.in,127.0.0.1", "CORS_ORIGINS": "https://shop.in",
            "POSTGRES_PASSWORD": "s3cret-pass", "PANDIT_NAME": "A", "PANDIT_PHONE": "+91 99999 11111",
            "PANDIT_WHATSAPP": "919999911111", "RAZORPAY_KEY_ID": "k", "RAZORPAY_KEY_SECRET": "s",
            "RAZORPAY_WEBHOOK_SECRET": "w", "HTTPS": "true"}
    assert problems(good, False) == []
    bad = {**good, "ADMIN_PASSWORD": "ChangeMe#2026", "ALLOWED_HOSTS": "*", "RAZORPAY_WEBHOOK_SECRET": "", "HTTPS": ""}
    assert len(problems(bad, True)) == 5


# ---------------------------------------------------------------- races and recovery
def lapse(r):
    past = datetime.now(UTC) - timedelta(minutes=1)
    Booking.objects.filter(order_id=r.data["order_id"]).update(hold_expires_at=past)
    SlotLock.objects.filter(booking__order_id=r.data["order_id"]).update(expires_at=past)


def test_late_payment_cannot_double_book_an_unswept_hold(api, rzp):
    a = book(api)
    order_a = checkout(api, a).data["razorpay_order_id"]
    expire(a)
    b = book(api)
    order_b = checkout(api, b).data["razorpay_order_id"]
    lapse(b)  # lapsed, but nothing has swept it yet
    verify(api, a, order_a, rzp.pay(order_a))
    verify(api, b, order_b, rzp.pay(order_b))
    assert sorted([booking(a).status, booking(b).status]) == ["confirmed", "expired"]
    assert Payment.objects.get(booking=booking(b)).refund_status in ("pending", "processed")


def test_capture_race_is_not_an_error(api, rzp, monkeypatch):
    r = book(api)
    order = checkout(api, r).data["razorpay_order_id"]
    pid = rzp.pay(order)
    stale = {**rzp.payments[pid], "status": "authorized"}

    def already_captured(*a):
        raise gateway.GatewayError("already captured", permanent=True)

    monkeypatch.setattr(gateway, "capture", already_captured)
    assert webhook(api, "payment.authorized", **stale).status_code == 200
    assert booking(r).status == "confirmed"


def test_failed_refund_of_a_late_payment_can_be_retried(api, rzp, admin_api):
    r = book(api)
    order = checkout(api, r).data["razorpay_order_id"]
    expire(r)
    book(api)
    rzp.fail_refund = gateway.GatewayError("no balance", permanent=True)
    verify(api, r, order, rzp.pay(order))
    outbox.process(50)
    p = Payment.objects.get()
    assert p.refund_status == "failed"
    rzp.fail_refund = None
    assert admin_api.post(f"/api/v1/admin/payments/{p.pk}/refund").status_code == 200
    outbox.process(50)
    assert Payment.objects.get().refund_status == "processed"


def test_reassigning_back_and_forth_sends_every_message(api, rzp, admin_api, second):
    r, _, _ = paid_booking(api, rzp, pandit=second.pk)
    first = Pandit.objects.exclude(pk=second.pk).get()
    url = f"/api/v1/admin/bookings/{r.data['order_id']}/assign"
    for target in (first, second, first):
        assert admin_api.post(url, {"pandit_id": target.pk}, format="json").status_code == 200
    sent = OutboxEvent.objects.filter(kind="whatsapp", payload__to=second.phone, payload__event="job_removed")
    assert sent.count() == 2
