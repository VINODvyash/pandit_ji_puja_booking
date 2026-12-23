"""Pandit logins, leave, earnings and payouts, cash balance, rescheduling and ratings."""
import pytest

from bookings.models import Booking, SlotLock
from core import backup
from pandits.models import Pandit

from .conftest import auth, book, drain, future_date

PASSWORD = "Pandit#Pass42"


def confirmed(api, admin_api, **over):
    r = book(api, **over)
    assert r.status_code == 201, r.data
    oid, token = r.data["order_id"], r.data["access_token"]
    pid = api.post(f"/api/v1/bookings/{oid}/payments", {"utr": f"UTR{oid[-8:]}X"}, format="json",
                   HTTP_X_BOOKING_TOKEN=token).data["payments"][0]["id"]
    assert admin_api.post(f"/api/v1/admin/payments/{pid}/verify").status_code == 200
    return oid, {"HTTP_X_BOOKING_TOKEN": token}


def pandit_login(admin_api, api, pandit):
    r = admin_api.post(f"/api/v1/admin/pandits/{pandit.pk}/login", {"password": PASSWORD}, format="json")
    assert r.status_code == 200, r.data
    r = api.post("/api/v1/auth/login", {"phone": pandit.phone, "password": PASSWORD}, format="json")
    assert r.status_code == 200, r.data
    assert r.data["user"]["role"] == "pandit"
    from rest_framework.test import APIClient
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {r.data['access']}")
    return c, r.data


@pytest.fixture
def pandit():
    return Pandit.objects.get()


def test_pandit_sees_only_own_jobs_and_no_contact_after_completion(api, admin_api, user_api, pandit):
    oid, _ = confirmed(api, admin_api)
    other = Pandit.objects.create(name="Other", phone="+919833333333", expertise=pandit.expertise)
    mine, _data = pandit_login(admin_api, api, pandit)
    theirs, _data = pandit_login(admin_api, api, other)
    jobs = mine.get("/api/v1/pandit/me").data["upcoming"]
    assert [j["order_id"] for j in jobs] == [oid]
    assert jobs[0]["customer"]["phone"] and jobs[0]["address"]
    assert theirs.get("/api/v1/pandit/me").data["upcoming"] == []
    assert user_api.get("/api/v1/pandit/me").status_code == 403
    admin_api.post(f"/api/v1/admin/bookings/{oid}/complete")
    done = mine.get("/api/v1/pandit/me").data["completed"][0]
    assert "customer" not in done and "address" not in done


def test_password_reset_and_removal_end_sessions(api, admin_api, pandit):
    c, data = pandit_login(admin_api, api, pandit)
    admin_api.post(f"/api/v1/admin/pandits/{pandit.pk}/login", {"password": "Another#Pass77"}, format="json")
    assert c.get("/api/v1/pandit/me").status_code == 401
    assert api.post("/api/v1/auth/refresh", {"refresh": data["refresh"]}, format="json").status_code == 401
    assert admin_api.delete(f"/api/v1/admin/pandits/{pandit.pk}/login").status_code == 204
    r = api.post("/api/v1/auth/login", {"phone": pandit.phone, "password": "Another#Pass77"}, format="json")
    assert r.status_code == 200 and r.data["user"]["role"] == "customer"


def test_login_cannot_take_over_owner_and_weak_password_refused(admin_api, admin, pandit):
    url = f"/api/v1/admin/pandits/{pandit.pk}/login"
    assert admin_api.post(url, {"password": "123"}, format="json").status_code == 400
    pandit.phone = admin.phone
    pandit.save()
    assert admin_api.post(url, {"password": PASSWORD}, format="json").status_code == 409


def test_leave_blocks_slots_reports_clashes_and_keeps_owner_blocks(api, admin_api, pandit):
    oid, _ = confirmed(api, admin_api)
    mine, _data = pandit_login(admin_api, api, pandit)
    day, busy = future_date(6), future_date()
    r = mine.post("/api/v1/pandit/leave", {"date_from": day, "date_to": day, "reason": "family"}, format="json")
    assert r.status_code == 201 and r.data["leave"] == [{"date": day, "reason": "family"}]
    assert book(api, date=day).status_code == 409
    r = mine.post("/api/v1/pandit/leave", {"date_from": busy, "date_to": busy}, format="json")
    assert r.data["bookings_to_reassign"] == [oid]
    admin_api.post("/api/v1/admin/blocks", {"date_from": day, "date_to": day, "pandit_id": pandit.pk,
                                            "start_time": "00:00", "end_time": "05:00"}, format="json")
    other_day = future_date(8)
    admin_api.post("/api/v1/admin/blocks", {"date_from": other_day, "date_to": other_day, "pandit_id": pandit.pk},
                   format="json")
    mine.delete(f"/api/v1/pandit/leave?date_from={other_day}&date_to={other_day}")
    assert book(api, date=other_day).status_code == 409  # owner's block is still there
    mine.delete(f"/api/v1/pandit/leave?date_from={day}&date_to={day}")
    assert book(api, date=day).status_code == 201


def test_earnings_cash_collected_and_payout(api, admin_api, pandit):
    admin_api.patch(f"/api/v1/admin/pandits/{pandit.pk}", {"share_percent": 80}, format="json")
    oid, hdr = confirmed(api, admin_api)
    b = Booking.objects.get(order_id=oid)
    admin_api.post(f"/api/v1/admin/bookings/{oid}/complete")
    url = f"/api/v1/admin/pandits/{pandit.pk}/payouts"
    assert admin_api.get(url).data["owed"] == b.total * 80 // 100
    r = admin_api.post(f"/api/v1/admin/bookings/{oid}/cash", {"collected_by": "pandit"}, format="json")
    assert r.status_code == 200 and r.data["pricing"]["due_amount"] == 0
    owed = b.total * 80 // 100 - (b.total - b.advance_amount)
    assert admin_api.get(url).data["owed"] == owed
    assert admin_api.post(f"/api/v1/admin/bookings/{oid}/cash", {"collected_by": "business"}, format="json").status_code == 409
    r = admin_api.post(url, {"amount": 100, "method": "upi", "reference": "x1"}, format="json")
    assert r.status_code == 201 and r.data["owed"] == owed - 100
    assert admin_api.post(url, {"amount": -5, "method": "upi"}, format="json").status_code == 400
    assert api.get(url).status_code == 401


def test_reschedule_moves_the_slot_and_frees_the_old_one(api, admin_api):
    oid, hdr = confirmed(api, admin_api)
    url = f"/api/v1/bookings/{oid}/reschedule"
    assert api.post(url, {"date": future_date(5), "time": "10:00"}, format="json").status_code == 404
    r = api.post(url, {"date": future_date(5), "time": "10:00"}, format="json", **hdr)
    assert r.status_code == 200 and r.data["date"] == future_date(5) and r.data["status"] == "confirmed"
    assert book(api).status_code == 201  # old time is free again
    assert book(api, date=future_date(5)).status_code == 409
    drain()


def test_reschedule_into_taken_time_changes_nothing(api, admin_api):
    oid, hdr = confirmed(api, admin_api)
    assert book(api, date=future_date(5)).status_code == 201
    before = set(SlotLock.objects.filter(booking__order_id=oid).values_list("unit", flat=True))
    r = api.post(f"/api/v1/bookings/{oid}/reschedule", {"date": future_date(5), "time": "10:00"}, format="json", **hdr)
    assert r.status_code == 409
    assert set(SlotLock.objects.filter(booking__order_id=oid).values_list("unit", flat=True)) == before
    # overlapping its own old time is fine
    r = api.post(f"/api/v1/bookings/{oid}/reschedule", {"date": future_date(), "time": "10:30"}, format="json", **hdr)
    assert r.status_code == 200, r.data


def test_reschedule_limit(api, admin_api):
    oid, hdr = confirmed(api, admin_api)
    url = f"/api/v1/bookings/{oid}/reschedule"
    for days in (5, 6):
        assert api.post(url, {"date": future_date(days), "time": "10:00"}, format="json", **hdr).status_code == 200
    r = api.post(url, {"date": future_date(7), "time": "10:00"}, format="json", **hdr)
    assert r.status_code == 409 and r.data["error"]["code"] == "too_many_changes"
    assert admin_api.post(url, {"date": future_date(7), "time": "10:00"}, format="json").status_code == 200


def test_rating_once_after_completion_and_shown_as_average(api, admin_api):
    oid, hdr = confirmed(api, admin_api)
    url = f"/api/v1/bookings/{oid}/review"
    assert api.post(url, {"rating": 5}, format="json", **hdr).status_code == 409
    admin_api.post(f"/api/v1/admin/bookings/{oid}/complete")
    assert api.post(url, {"rating": 6}, format="json", **hdr).status_code == 400
    assert api.post(url, {"rating": 4, "comment": "good"}, format="json", **hdr).status_code == 201
    assert api.post(url, {"rating": 1}, format="json", **hdr).status_code == 409
    listed = api.get("/api/v1/pandits").data["results"][0]
    assert listed["rating"] == {"average": 4.0, "count": 1} and "phone" not in listed
    rid = admin_api.get("/api/v1/admin/reviews").data["results"][0]["id"]
    admin_api.patch(f"/api/v1/admin/reviews/{rid}", {"hidden": True}, format="json")
    assert api.get("/api/v1/pandits").data["results"][0]["rating"]["count"] == 0


def test_backup_restores_logins_reviews_and_payouts(api, admin, admin_api, pandit):
    admin_api.patch(f"/api/v1/admin/pandits/{pandit.pk}", {"share_percent": 70}, format="json")
    pandit_login(admin_api, api, pandit)
    oid, hdr = confirmed(api, admin_api)
    admin_api.post(f"/api/v1/admin/bookings/{oid}/complete")
    api.post(f"/api/v1/bookings/{oid}/review", {"rating": 5}, format="json", **hdr)
    admin_api.post(f"/api/v1/admin/pandits/{pandit.pk}/payouts", {"amount": 50, "method": "cash"}, format="json")
    snap = backup.create_backup()
    backup.restore_backup(snap["backup_id"])
    p = Pandit.objects.get()
    assert p.user_id and p.payouts.count() == 1
    assert Booking.objects.get(order_id=oid).review.rating == 5
    assert auth(p.user).get("/api/v1/pandit/me").status_code == 200


def test_leave_survives_cancel_and_move_of_a_booking_on_that_day(api, admin_api, pandit):
    day = future_date()
    first, hdr = confirmed(api, admin_api)
    second, hdr2 = confirmed(api, admin_api, time="15:00")
    mine, _data = pandit_login(admin_api, api, pandit)
    mine.post("/api/v1/pandit/leave", {"date_from": day, "date_to": day}, format="json")
    assert api.post(f"/api/v1/bookings/{first}/cancel", {}, format="json", **hdr).status_code == 200
    r = api.post(f"/api/v1/bookings/{second}/reschedule", {"date": future_date(5), "time": "10:00"}, format="json", **hdr2)
    assert r.status_code == 200
    for time in ("10:00", "15:00"):
        assert book(api, date=day, time=time).status_code == 409
    r = api.post(f"/api/v1/bookings/{second}/reschedule", {"date": day, "time": "10:00"}, format="json", **hdr2)
    assert r.status_code == 409


def test_existing_account_is_not_taken_over_without_confirmation(admin_api, customer, pandit):
    pandit.phone = customer.phone
    pandit.save()
    url = f"/api/v1/admin/pandits/{pandit.pk}/login"
    r = admin_api.post(url, {"password": PASSWORD}, format="json")
    assert r.status_code == 409 and r.data["error"]["code"] == "account_exists"
    customer.refresh_from_db()
    assert customer.check_password("Str0ng#Pass1")
    assert admin_api.post(url, {"password": PASSWORD, "replace": True}, format="json").status_code == 200
    assert admin_api.post(url, {"password": PASSWORD}, format="json").status_code == 200  # plain reset afterwards


def test_double_submitted_payout_is_recorded_once(admin_api, pandit):
    url = f"/api/v1/admin/pandits/{pandit.pk}/payouts"
    body = {"amount": 500, "method": "upi", "reference": "t1"}
    assert admin_api.post(url, body, format="json").status_code == 201
    assert admin_api.post(url, body, format="json").status_code == 409
    assert pandit.payouts.count() == 1


def test_move_picker_offers_times_overlapping_the_current_one(api, admin_api):
    oid, hdr = confirmed(api, admin_api)
    slots = api.get(f"/api/v1/bookings/{oid}/slots?date={future_date()}", **hdr).data["slots"]
    assert next(s for s in slots if s["time"] == "10:30")["available"]
    assert api.get(f"/api/v1/bookings/{oid}/slots?date={future_date()}").status_code == 404


def test_public_pandits_keep_the_owner_order(api, pandit):
    Pandit.objects.filter(pk=pandit.pk).update(name="Mmm", sort_order=10)
    Pandit.objects.create(name="Zed", phone="+919833333331", expertise=[], sort_order=50)
    Pandit.objects.create(name="Aaa", phone="+919833333332", expertise=[], sort_order=200)
    assert [p["name"] for p in api.get("/api/v1/pandits").data["results"]] == ["Mmm", "Zed", "Aaa"]
