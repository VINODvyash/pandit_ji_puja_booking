from datetime import timedelta

import pytest
from django.utils import timezone

from bookings.models import Booking, Payment, SlotLock
from core import mongo, outbox
from core.models import OutboxEvent

from .conftest import book, drain, future_date, new_captcha, payload


def tok(r):
    return {"HTTP_X_BOOKING_TOKEN": r.data["access_token"]}


# ---------------------------------------------------------------- quote
def test_quote_basic_vs_full_package(api):
    basic = api.post("/api/v1/quote", {"puja": "satyanarayan-katha", "package": "basic"}, format="json").data
    full = api.post("/api/v1/quote", {"puja": "satyanarayan-katha", "package": "full"}, format="json").data
    assert (basic["total"], basic["advance_amount"], basic["balance_amount"]) == (2100, 630, 1470)
    assert full["total"] == 3600 and full["package"]["includes_materials"]


def test_quote_add_ons_festival_and_errors(api):
    q = {"puja": "satyanarayan-katha", "package": "basic", "add_ons": ["flowers", "prasad", "flowers"], "festival": "Diwali"}
    r = api.post("/api/v1/quote", q, format="json").data
    assert r["subtotal"] == 2100 + 300 + 400 and r["advance_percent"] == 50  # duplicates ignored
    assert r["advance_amount"] + r["balance_amount"] == r["total"]
    both = {"puja": "satyanarayan-katha", "package": "full", "add_ons": ["flowers"]}
    assert api.post("/api/v1/quote", both, format="json").data["error"]["code"] == "add_on_included"
    assert api.post("/api/v1/quote", {**q, "add_ons": ["nope"]}, format="json").status_code == 400
    assert api.post("/api/v1/quote", {**q, "festival": "Fake Fest"}, format="json").status_code == 400
    assert api.post("/api/v1/quote", {**q, "package": "gold"}, format="json").status_code == 400
    assert api.post("/api/v1/quote", {"puja": "nope"}, format="json").status_code == 404


# ---------------------------------------------------------------- slots
def test_slots_and_calendar(api):
    d = future_date(5)
    r = api.get(f"/api/v1/pujas/satyanarayan-katha/slots?date={d}").data
    times = [s["time"] for s in r["slots"]]
    assert times[0] == "06:00" and times[-1] == "17:30" and all(s["available"] for s in r["slots"])  # 150 min must end by 20:00
    cal = api.get(f"/api/v1/pujas/satyanarayan-katha/calendar?month={d[:7]}").data
    assert any(day["date"] == d and day["available_slots"] == len(times) for day in cal["days"])
    assert api.get("/api/v1/pujas/satyanarayan-katha/slots?date=2026-13-40").status_code == 400
    assert api.get("/api/v1/pujas/satyanarayan-katha/calendar?month=2026-1").status_code == 400
    assert api.get(f"/api/v1/pujas/nope/slots?date={d}").status_code == 404


def test_booking_blocks_overlapping_slots_including_buffer(api):
    d = future_date(5)
    assert book(api, date=d, time="10:00").status_code == 201  # 150 min + 30 min buffer -> 10:00-13:00 locked
    slots = {s["time"]: s for s in api.get(f"/api/v1/pujas/satyanarayan-katha/slots?date={d}").data["slots"]}
    assert not slots["10:00"]["available"] and slots["10:00"]["reason"] == "booked"
    assert not slots["08:00"]["available"]  # 08:00 + 150 min would overlap 10:00
    assert not slots["12:30"]["available"]
    assert not slots["07:30"]["available"]  # its 30-min buffer would run into the 10:00 booking
    assert slots["13:00"]["available"] and slots["07:00"]["available"]


def test_slot_rules(api):
    assert book(api, time="10:15").status_code == 400  # not on a 30-minute boundary
    assert book(api, time="05:00").data["error"]["code"] == "outside_hours"
    assert book(api, time="18:00").data["error"]["code"] == "outside_hours"  # would run past 20:00
    soon = timezone.now().astimezone().date().isoformat()
    assert book(api, date=soon, time="06:00").status_code == 400
    far = future_date(400)
    assert book(api, date=far).data["error"]["code"] == "too_far"
    assert book(api, date="2020-01-01").status_code == 400


# ---------------------------------------------------------------- create
def test_guest_needs_captcha(api):
    assert book(api, with_captcha=False).data["error"]["code"] == "captcha_failed"
    body = {**payload(), "captcha_id": "00000000-0000-0000-0000-000000000000", "captcha_answer": "x"}
    assert api.post("/api/v1/bookings", body, format="json").data["error"]["code"] == "captcha_failed"


def test_captcha_is_single_use_and_burns_after_wrong_guesses(api):
    r = api.get("/api/v1/captcha")
    assert r.status_code == 200 and r.data["svg"].startswith("<svg") and "answer" not in r.data
    c = new_captcha()
    assert book(api, **c, date=future_date(6)).status_code == 201
    assert book(api, **c, date=future_date(7)).status_code == 400  # already consumed
    c2 = new_captcha()
    for _ in range(3):
        book(api, captcha_id=c2["captcha_id"], captcha_answer="WRONG", date=future_date(8))
    assert book(api, **c2, date=future_date(8)).status_code == 400  # burned


def test_create_booking_snapshot_address_location_and_links(api):
    r = book(api, package="full", add_ons=[], festival="Diwali")
    assert r.status_code == 201
    d = r.data
    assert d["order_id"].startswith("PJ-") and d["status"] == "pending_payment" and d["access_token"]
    assert d["customer"]["phone"] == "+919876500001"
    assert d["pricing"] == {"subtotal": 3600, "total": 3600, "advance_percent": 50, "advance_amount": 1800,
                            "balance_amount": 1800, "paid_amount": 0, "due_amount": 3600}
    assert d["address"]["map_url"] == "https://www.google.com/maps?q=26.912400,75.787300"
    assert d["whatsapp_link"].startswith("https://wa.me/919876543210?text=") and "%0A" in d["whatsapp_link"]
    assert "%250A" not in d["whatsapp_link"]  # newline encoded once, not twice


def test_address_without_coordinates_uses_text_map_link(api):
    body = payload()
    del body["address"]["lat"], body["address"]["lng"]
    r = api.post("/api/v1/bookings", {**body, **new_captcha()}, format="json")
    assert r.data["address"]["map_url"].startswith("https://www.google.com/maps/search/?api=1&query=")
    body["address"]["lat"] = "26.9"
    assert api.post("/api/v1/bookings", {**body, **new_captcha()}, format="json").status_code == 400  # lat without lng


@pytest.mark.parametrize("patch", [
    {"customer": {"name": "A", "phone": "9876543210"}},
    {"customer": {"name": "Asha", "phone": "123"}},
    {"address": {"line1": "x", "city": "J", "state": "R", "pincode": "12"}},
    {"puja": "nope"},
])
def test_create_validation(api, patch):
    assert book(api, **patch).status_code in (400, 404)


def test_double_booking_same_slot_is_rejected(api):
    d = future_date(9)
    assert book(api, date=d).status_code == 201
    r = book(api, date=d)
    assert r.status_code == 409 and r.data["error"]["code"] == "slot_taken"
    assert Booking.objects.count() == 1  # the failed attempt left nothing behind


@pytest.mark.django_db(transaction=True)
def test_concurrent_requests_only_one_wins():
    from concurrent.futures import ThreadPoolExecutor

    from django.db import connection
    from rest_framework.test import APIClient

    d = future_date(10)

    def attempt(_):
        c = APIClient()
        try:
            return book(c, date=d).status_code
        finally:
            connection.close()

    with ThreadPoolExecutor(6) as pool:
        codes = sorted(pool.map(attempt, range(6)))
    assert codes.count(201) == 1 and codes.count(409) == 5
    assert Booking.objects.count() == 1


# ---------------------------------------------------------------- access control
def test_booking_access_rules(api, user_api, admin_api, customer):
    r = book(api)
    oid = r.data["order_id"]
    assert api.get(f"/api/v1/bookings/{oid}").status_code == 404  # no token
    assert api.get(f"/api/v1/bookings/{oid}", HTTP_X_BOOKING_TOKEN="wrong").status_code == 404
    assert api.get(f"/api/v1/bookings/{oid}", **tok(r)).status_code == 200
    assert user_api.get(f"/api/v1/bookings/{oid}").status_code == 404  # someone else's booking
    assert admin_api.get(f"/api/v1/bookings/{oid}").status_code == 200
    mine = user_api.post("/api/v1/bookings", payload(date=future_date(11)), format="json")  # logged in: no captcha
    assert mine.status_code == 201
    assert user_api.get(f"/api/v1/bookings/{mine.data['order_id']}").status_code == 200
    assert [b["order_id"] for b in user_api.get("/api/v1/me/bookings").data["results"]] == [mine.data["order_id"]]
    assert api.get("/api/v1/me/bookings").status_code == 401


# ---------------------------------------------------------------- payments
def test_payment_info_builds_upi_link_and_qr(api):
    r = book(api)
    info = api.get(f"/api/v1/bookings/{r.data['order_id']}/payment-info", **tok(r)).data
    assert info["kind"] == "advance" and info["amount"] == 630
    assert info["upi_link"].startswith("upi://pay?pa=panditji%40upi") and "am=630.00" in info["upi_link"]
    assert "cu=INR" in info["upi_link"] and r.data["order_id"] in info["upi_link"]
    assert info["qr_svg"].lstrip().startswith("<?xml") or "<svg" in info["qr_svg"]


def test_full_lifecycle_advance_verify_balance_complete(api, admin_api):
    r = book(api, package="full")
    oid, t = r.data["order_id"], tok(r)
    pay = api.post(f"/api/v1/bookings/{oid}/payments", {"utr": "utr123456789"}, format="json", **t)
    assert pay.status_code == 201 and pay.data["status"] == "payment_submitted" and pay.data["hold_expires_at"] is None
    p = pay.data["payments"][0]
    assert p["amount"] == 1080 and p["utr"] == "UTR123456789" and p["status"] == "submitted"
    assert SlotLock.objects.filter(booking__order_id=oid, expires_at__isnull=False).count() == 0  # hold lifted

    v = admin_api.post(f"/api/v1/admin/payments/{p['id']}/verify")
    assert v.status_code == 200 and v.data["status"] == "confirmed" and v.data["pricing"]["paid_amount"] == 1080
    assert admin_api.post(f"/api/v1/admin/payments/{p['id']}/verify").status_code == 409  # not twice

    assert api.get(f"/api/v1/bookings/{oid}/payment-info", **t).data["kind"] == "balance"
    bal = api.post(f"/api/v1/bookings/{oid}/payments", {"kind": "balance", "utr": "BAL987654321"}, format="json", **t)
    assert bal.status_code == 201
    assert api.post(f"/api/v1/bookings/{oid}/payments", {"kind": "balance", "utr": "BAL000000002"}, format="json", **t).status_code == 409
    v2 = admin_api.post(f"/api/v1/admin/payments/{bal.data['payments'][1]['id']}/verify")
    assert v2.data["pricing"]["due_amount"] == 0
    assert api.post(f"/api/v1/bookings/{oid}/payments", {"kind": "balance", "utr": "BAL000000003"}, format="json", **t).status_code == 409
    assert admin_api.post(f"/api/v1/admin/bookings/{oid}/complete").data["status"] == "completed"
    assert admin_api.post(f"/api/v1/admin/bookings/{oid}/complete").status_code == 409


def test_utr_rules(api):
    a, b = book(api), book(api, date=future_date(12))
    url = lambda r: f"/api/v1/bookings/{r.data['order_id']}/payments"  # noqa: E731
    assert api.post(url(a), {"utr": "short"}, format="json", **tok(a)).data["error"]["code"] == "invalid_utr"
    assert api.post(url(a), {"utr": "has space 123"}, format="json", **tok(a)).status_code == 400
    assert api.post(url(a), {"utr": "ABCD12345678"}, format="json", **tok(a)).status_code == 201
    r = api.post(url(b), {"utr": "abcd12345678"}, format="json", **tok(b))  # same UTR, different case
    assert r.status_code == 409 and r.data["error"]["code"] == "utr_used"
    assert api.post(url(a), {"utr": "ZZZZ12345678"}, format="json", **tok(a)).status_code == 409  # already submitted
    assert Payment.objects.count() == 1


def test_reject_payment_reopens_hold_and_allows_retry(api, admin_api):
    r = book(api)
    oid, t = r.data["order_id"], tok(r)
    pid = api.post(f"/api/v1/bookings/{oid}/payments", {"utr": "WRONG1234567"}, format="json", **t).data["payments"][0]["id"]
    rej = admin_api.post(f"/api/v1/admin/payments/{pid}/reject", {"note": "not in bank"}, format="json")
    assert rej.data["status"] == "pending_payment" and rej.data["hold_expires_at"]
    assert api.post(f"/api/v1/bookings/{oid}/payments", {"utr": "RIGHT1234567"}, format="json", **t).status_code == 201
    assert admin_api.post("/api/v1/admin/payments/999999/verify").status_code == 404


def test_only_admin_can_verify(api, user_api):
    r = book(api)
    pid = api.post(f"/api/v1/bookings/{r.data['order_id']}/payments", {"utr": "ABCD12345678"}, format="json", **tok(r)).data["payments"][0]["id"]
    assert user_api.post(f"/api/v1/admin/payments/{pid}/verify").status_code == 403
    assert api.post(f"/api/v1/admin/payments/{pid}/verify").status_code == 401


# ---------------------------------------------------------------- expiry and cancellation
def test_unpaid_hold_expires_and_frees_the_slot(api):
    d = future_date(13)
    r = book(api, date=d)
    Booking.objects.update(hold_expires_at=timezone.now() - timedelta(minutes=1))
    slots = api.get(f"/api/v1/pujas/satyanarayan-katha/slots?date={d}").data["slots"]
    assert all(s["available"] for s in slots)  # reading slots sweeps expired holds
    assert Booking.objects.get(order_id=r.data["order_id"]).status == "expired"
    late = api.post(f"/api/v1/bookings/{r.data['order_id']}/payments", {"utr": "LATE12345678"}, format="json", **tok(r))
    assert late.status_code == 409 and late.data["error"]["code"] == "booking_expired"
    assert book(api, date=d).status_code == 201  # someone else can now book it


def test_cancel_before_payment_releases_slot(api):
    d = future_date(14)
    r = book(api, date=d)
    c = api.post(f"/api/v1/bookings/{r.data['order_id']}/cancel", {"reason": "changed plan"}, format="json", **tok(r))
    assert c.status_code == 200 and c.data["status"] == "cancelled" and not c.data["refund_due"]
    assert book(api, date=d).status_code == 201
    assert api.post(f"/api/v1/bookings/{r.data['order_id']}/cancel", {}, format="json", **tok(r)).status_code == 409


def test_cancel_confirmed_refund_and_late_cutoff(api, admin_api):
    r = book(api, date=future_date(5))
    oid, t = r.data["order_id"], tok(r)
    pid = api.post(f"/api/v1/bookings/{oid}/payments", {"utr": "ADV123456789"}, format="json", **t).data["payments"][0]["id"]
    admin_api.post(f"/api/v1/admin/payments/{pid}/verify")
    c = api.post(f"/api/v1/bookings/{oid}/cancel", {}, format="json", **t)
    assert c.data["status"] == "cancelled" and c.data["refund_due"] is True

    r2 = book(api, date=future_date(5), time="14:00")
    oid2, t2 = r2.data["order_id"], tok(r2)
    pid2 = api.post(f"/api/v1/bookings/{oid2}/payments", {"utr": "ADV222222222"}, format="json", **t2).data["payments"][0]["id"]
    admin_api.post(f"/api/v1/admin/payments/{pid2}/verify")
    Booking.objects.filter(order_id=oid2).update(start_at=timezone.now() + timedelta(hours=5))
    late = api.post(f"/api/v1/bookings/{oid2}/cancel", {}, format="json", **t2)
    assert late.status_code == 409 and late.data["error"]["code"] == "too_late_to_cancel"
    forced = admin_api.post(f"/api/v1/bookings/{oid2}/cancel", {"reason": "pandit unwell"}, format="json")
    # the business is cancelling, so the advance goes back even at short notice (manual UPI: owner sends it)
    assert forced.status_code == 200 and forced.data["refund_due"] is True
    assert forced.data["payments"][0]["refund_status"] == "manual"


# ---------------------------------------------------------------- history and notifications
def test_history_is_stored_in_mongodb(api, admin_api):
    r = book(api)
    oid, t = r.data["order_id"], tok(r)
    pid = api.post(f"/api/v1/bookings/{oid}/payments", {"utr": "HIST12345678"}, format="json", **t).data["payments"][0]["id"]
    admin_api.post(f"/api/v1/admin/payments/{pid}/verify")
    drain()
    events = [e["event"] for e in api.get(f"/api/v1/bookings/{oid}/history", **t).data["events"]]
    assert events == ["created", "payment_submitted", "payment_verified", "confirmed"]
    assert mongo.db().booking_events.count_documents({"order_id": oid}) == 4
    drain()  # idempotent: re-running delivers nothing twice
    assert mongo.db().booking_events.count_documents({"order_id": oid}) == 4


def test_whatsapp_messages_are_queued_and_delivered(api, admin_api, caplog):
    import logging
    caplog.set_level(logging.INFO)
    r = book(api)
    oid, t = r.data["order_id"], tok(r)
    pid = api.post(f"/api/v1/bookings/{oid}/payments", {"utr": "WA1234567890"}, format="json", **t).data["payments"][0]["id"]
    admin_api.post(f"/api/v1/admin/payments/{pid}/verify")
    sent = drain()
    msgs = [e.payload for e in OutboxEvent.objects.filter(kind="whatsapp")]
    to = {(m["event"], m["to"]) for m in msgs}
    assert ("booking_created", "+919876543210") in to and ("booking_created", "+919876500001") in to
    assert ("booking_confirmed", "+919876500001") in to
    assert sent >= len(msgs) and OutboxEvent.objects.filter(status="pending").count() == 0
    confirmed = next(m for m in msgs if m["event"] == "booking_confirmed" and m["to"] == "+919876500001")
    assert oid in confirmed["text"] and "12 MG Road" in confirmed["text"] and "Balance to pay" in confirmed["text"]
    assert any("[whatsapp:console]" in rec.message for rec in caplog.records)


def test_outbox_retries_then_succeeds_and_gives_up(api, monkeypatch):
    from bookings import whatsapp
    book(api)
    calls = {"n": 0}

    def flaky(to, text, template=None):
        calls["n"] += 1
        if calls["n"] <= 2:
            raise whatsapp.SendError("provider timeout")
        return "ok"
    monkeypatch.setattr(whatsapp, "send", flaky)
    outbox.process(50)
    failed = OutboxEvent.objects.filter(kind="whatsapp", attempts__gt=0)
    assert failed.count() == 2 and all(e.status == "pending" and e.next_attempt_at > timezone.now() for e in failed)
    OutboxEvent.objects.update(next_attempt_at=timezone.now())
    outbox.process(50)
    assert OutboxEvent.objects.filter(kind="whatsapp", status="done").count() == 2

    def perm(*a, **k):
        raise whatsapp.SendError("bad token", permanent=True)
    monkeypatch.setattr(whatsapp, "send", perm)
    book(api, date=future_date(20))
    outbox.process(50)
    assert OutboxEvent.objects.filter(kind="whatsapp", status="failed").count() == 2  # permanent errors stop at once


def test_reminder_queued_once_for_next_day_bookings(api, admin_api):
    from bookings import services
    r = book(api)
    oid, t = r.data["order_id"], tok(r)
    pid = api.post(f"/api/v1/bookings/{oid}/payments", {"utr": "REM123456789"}, format="json", **t).data["payments"][0]["id"]
    admin_api.post(f"/api/v1/admin/payments/{pid}/verify")
    Booking.objects.filter(order_id=oid).update(start_at=timezone.now() + timedelta(hours=20))
    assert services.queue_reminders() == 1 and services.queue_reminders() == 0
    assert OutboxEvent.objects.filter(kind="whatsapp", payload__event="reminder").count() == 1


# ---------------------------------------------------------------- admin
def test_admin_list_filter_search_stats_blocks(api, admin_api):
    d = future_date(15)
    a = book(api, date=d)
    book(api, date=future_date(16), customer={"name": "Rohit Das", "phone": "9000011111"})
    r = admin_api.get("/api/v1/admin/bookings")
    assert r.data["count"] == 2
    assert admin_api.get("/api/v1/admin/bookings?q=rohit").data["count"] == 1
    assert admin_api.get("/api/v1/admin/bookings?q=" + a.data["order_id"]).data["count"] == 1
    assert admin_api.get(f"/api/v1/admin/bookings?date_from={d}&date_to={d}").data["count"] == 1
    assert admin_api.get("/api/v1/admin/bookings?date_from=bad").status_code == 400
    s = admin_api.get("/api/v1/admin/stats").data
    assert s["bookings_by_status"]["pending_payment"] == 2

    blk = admin_api.post("/api/v1/admin/blocks", {"date_from": future_date(20), "date_to": future_date(20),
                                                  "start_time": "06:00", "end_time": "12:00", "reason": "temple trip"}, format="json")
    assert blk.status_code == 201 and blk.data["blocked_units"] == 12
    slots = api.get(f"/api/v1/pujas/rudrabhishek/slots?date={future_date(20)}").data["slots"]
    assert not next(s for s in slots if s["time"] == "08:00")["available"]
    assert next(s for s in slots if s["time"] == "13:00")["available"]
    clash = admin_api.post("/api/v1/admin/blocks", {"date_from": d, "date_to": d, "start_time": "09:00", "end_time": "12:00"}, format="json")
    assert clash.data["already_taken_units"]  # cannot block over an existing booking
    rm = admin_api.delete(f"/api/v1/admin/blocks?date_from={future_date(20)}&date_to={future_date(20)}")
    assert rm.data["removed_units"] == 12


def test_admin_booking_search_uses_elasticsearch_when_enabled(api, admin_api, monkeypatch):
    from core import search
    a = book(api)
    book(api, date=future_date(16))
    monkeypatch.setattr(search, "enabled", lambda: True)
    monkeypatch.setattr(search, "search_ids", lambda kind, q, filters=None, size=20: [a.data["order_id"]])
    r = admin_api.get("/api/v1/admin/bookings?q=ashaa")
    assert r.data["source"] == "elasticsearch" and r.data["count"] == 1
