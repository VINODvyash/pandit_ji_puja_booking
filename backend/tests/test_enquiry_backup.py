import gzip
import json
from datetime import UTC, datetime, timedelta

import pytest
from django.core.management import call_command

from accounts.models import User
from bookings.models import Booking, Payment
from core import backup, mongo, outbox
from core.models import OutboxEvent

from .conftest import book, future_date, new_captcha


def tok(r):
    return {"HTTP_X_BOOKING_TOKEN": r.data["access_token"]}


ENQ = {"name": "Meera", "phone": "98111 22233", "message": "Need a muhurat for griha pravesh in January", "puja": "griha-pravesh"}


# ------------------------------------------------------------------ enquiries
def test_enquiry_is_stored_in_mongodb_and_notifies(api, admin_api):
    r = api.post("/api/v1/enquiries", {**ENQ, **new_captcha()}, format="json")
    assert r.status_code == 201 and r.data["enquiry_id"]
    doc = mongo.db().enquiries.find_one({"enquiry_id": r.data["enquiry_id"]})
    assert doc["phone"] == "+919811122233" and doc["puja_name"] == "Griha Pravesh" and doc["status"] == "new"
    outbox.process(20)
    msgs = {m.payload["event"]: m.payload for m in OutboxEvent.objects.filter(kind="whatsapp")}
    assert "muhurat" in msgs["enquiry_received"]["text"] and msgs["enquiry_received"]["to"] == "+919876543210"
    assert msgs["enquiry_ack"]["to"] == "+919811122233"
    lst = admin_api.get("/api/v1/admin/enquiries?status=new").data
    assert lst["count"] == 1
    up = admin_api.patch(f"/api/v1/admin/enquiries/{r.data['enquiry_id']}", {"status": "contacted", "note": "called"}, format="json")
    assert up.data["status"] == "contacted"
    assert admin_api.get("/api/v1/admin/enquiries?status=new").data["count"] == 0


def test_enquiry_validation_and_captcha(api, user_api, admin_api):
    assert api.post("/api/v1/enquiries", ENQ, format="json").data["error"]["code"] == "captcha_failed"
    assert api.post("/api/v1/enquiries", {**ENQ, "message": "hi", **new_captcha()}, format="json").status_code == 400
    assert api.post("/api/v1/enquiries", {**ENQ, "phone": "12", **new_captcha()}, format="json").status_code == 400
    assert user_api.post("/api/v1/enquiries", ENQ, format="json").status_code == 201  # logged in: no captcha
    assert user_api.get("/api/v1/admin/enquiries").status_code == 403
    assert admin_api.get("/api/v1/admin/enquiries?status=weird").status_code == 400
    assert admin_api.patch("/api/v1/admin/enquiries/nope", {"status": "closed"}, format="json").status_code == 404


def test_enquiry_rate_limited(api, monkeypatch):
    from django.core.cache import cache
    from rest_framework.throttling import SimpleRateThrottle
    cache.clear()
    monkeypatch.setitem(SimpleRateThrottle.THROTTLE_RATES, "enquiry", "2/min")
    codes = [api.post("/api/v1/enquiries", {**ENQ, **new_captcha()}, format="json").status_code for _ in range(3)]
    assert codes == [201, 201, 429]


# ------------------------------------------------------------------ backups
def _make_data(api, admin_api):
    r = book(api, package="full")
    oid = r.data["order_id"]
    pid = api.post(f"/api/v1/bookings/{oid}/payments", {"utr": "BKP123456789"}, format="json", **tok(r)).data["payments"][0]["id"]
    admin_api.post(f"/api/v1/admin/payments/{pid}/verify")
    api.post("/api/v1/enquiries", {**ENQ, **new_captcha()}, format="json")
    outbox.process(50)
    return oid


def test_backup_contains_everything_and_restores_after_data_loss(api, admin_api):
    oid = _make_data(api, admin_api)
    meta = backup.create_backup("manual", "test")
    assert meta["counts"]["postgres_bookings"] == 1 and meta["counts"]["postgres_payments"] == 1
    assert meta["counts"]["mongo_enquiries"] == 1 and meta["counts"]["mongo_pujas"] == 5
    assert meta["counts"]["mongo_booking_events"] >= 4
    snap = json.loads(gzip.decompress(backup.read_blob(meta["backup_id"])))
    assert snap["postgres"]["bookings"][0]["fields"]["order_id"] == oid

    # disaster: lose bookings, payments, catalog and enquiries
    Payment.objects.all().delete()
    Booking.objects.all().delete()
    mongo.db().pujas.delete_many({})
    mongo.db().enquiries.delete_many({})
    assert api.get("/api/v1/pujas").data["count"] == 0

    res = backup.restore_backup(meta["backup_id"])
    assert res["safety_backup"] != meta["backup_id"]
    b = Booking.objects.get(order_id=oid)
    assert b.status == "confirmed" and b.paid_amount == b.advance_amount and b.payments.count() == 1
    assert api.get("/api/v1/pujas").data["count"] == 5 and mongo.db().enquiries.count_documents({}) == 1
    assert User.objects.filter(phone="+919822222222").exists()
    # primary keys keep counting from the right place after a restore
    again = book(api, date=future_date(9))
    assert again.status_code == 201
    # the restore itself can be undone through its safety backup
    assert backup.get_meta(res["safety_backup"])["kind"] == "pre-restore"


def test_restore_refuses_corrupt_or_missing_backup():
    meta = backup.create_backup()
    mongo.db().backup_chunks.update_one({"backup_id": meta["backup_id"]}, {"$set": {"data": b"tampered"}})
    with pytest.raises(backup.BackupError, match="corrupted"):
        backup.restore_backup(meta["backup_id"])
    with pytest.raises(backup.BackupError, match="not found"):
        backup.restore_backup("nope")


def test_backups_are_kept_30_days_then_pruned():
    old = backup.create_backup()
    fresh = backup.create_backup()
    assert (old["expires_at"] - old["created_at"]).days == 30
    assert backup.prune_backups() == 0
    assert backup.prune_backups(datetime.now(UTC) + timedelta(days=29)) == 0
    mongo.db().backup_meta.update_one({"backup_id": old["backup_id"]}, {"$set": {"expires_at": datetime.now(UTC) - timedelta(days=1)}})
    assert backup.prune_backups() == 1
    assert backup.get_meta(old["backup_id"]) is None and backup.get_meta(fresh["backup_id"])
    assert mongo.db().backup_chunks.count_documents({"backup_id": old["backup_id"]}) == 0  # data removed too


def test_scheduled_backup_runs_once_a_day():
    assert backup.run_scheduled() is not None  # none yet -> due
    assert backup.run_scheduled() is None  # taken minutes ago
    later = datetime.now(UTC) + timedelta(hours=25)
    assert backup.run_scheduled(later) is not None
    assert [m["kind"] for m in backup.list_backups()].count("scheduled") == 2


def test_backup_admin_api_and_cli(admin_api, user_api, capsys, tmp_path):
    assert user_api.get("/api/v1/admin/backups").status_code == 403
    r = admin_api.post("/api/v1/admin/backups")
    assert r.status_code == 201 and r.data["kind"] == "manual"
    lst = admin_api.get("/api/v1/admin/backups").data
    assert lst["retention_days"] == 30 and len(lst["results"]) == 1
    dl = admin_api.get(f"/api/v1/admin/backups/{r.data['backup_id']}/download")
    assert dl.status_code == 200 and json.loads(gzip.decompress(dl.content))["format"] == 1
    assert admin_api.get("/api/v1/admin/backups/nope/download").status_code == 404
    assert admin_api.get("/api/v1/admin/stats").data["last_backup_at"]

    out = tmp_path / "copy.json.gz"
    call_command("backup", to_file=str(out))
    assert out.exists() and "backup" in capsys.readouterr().out
    call_command("list_backups")
    from django.core.management.base import CommandError
    with pytest.raises(CommandError):
        call_command("restore", r.data["backup_id"])  # needs --yes
    call_command("restore", r.data["backup_id"], yes=True)
