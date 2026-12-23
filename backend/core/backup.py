"""Backups of everything: PostgreSQL (users, bookings, payments, slot locks) and MongoDB (catalog, history,
enquiries). A snapshot is one gzip-compressed JSON document stored in MongoDB (`backup_meta` + `backup_chunks`)
and deleted automatically after BACKUP_RETENTION_DAYS (30 by default). Restores replace current data with the
snapshot, after first taking a safety snapshot so a restore can itself be undone."""
import gzip
import hashlib
import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from importlib import import_module

from bson import Binary, json_util
from django.apps import apps
from django.conf import settings
from django.core import serializers
from django.core.management.color import no_style
from django.db import connection, transaction

from . import mongo

log = logging.getLogger(__name__)
CHUNK = 4 * 1024 * 1024
MONGO_COLLECTIONS = ["pujas", "festivals", "booking_events", "enquiries"]


def _pg_models():
    from accounts.models import User
    from bookings.models import Booking, GatewayOrder, Payment, Review, SlotLock
    from pandits.models import Leave, Pandit, Payout
    # restore order matters (parents before children)
    return [("users", User), ("pandits", Pandit), ("bookings", Booking), ("payments", Payment),
            ("gateway_orders", GatewayOrder), ("slot_locks", SlotLock), ("reviews", Review), ("payouts", Payout), ("leave", Leave)]


def _snapshot():
    pg = {label: json.loads(serializers.serialize("json", model.objects.all().order_by("pk"))) for label, model in _pg_models()}
    database = mongo.db()
    mg = {c: json.loads(json_util.dumps(list(database[c].find({})))) for c in MONGO_COLLECTIONS}
    return {"format": 1, "created_at": datetime.now(UTC).isoformat(), "postgres": pg, "mongo": mg}


def _counts(snap):
    return {**{f"postgres_{k}": len(v) for k, v in snap["postgres"].items()}, **{f"mongo_{k}": len(v) for k, v in snap["mongo"].items()}}


def create_backup(kind="manual", actor="system"):
    now = datetime.now(UTC)
    snap = _snapshot()
    raw = gzip.compress(json.dumps(snap, separators=(",", ":")).encode(), compresslevel=6)
    backup_id = now.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    database = mongo.db()
    for n in range(0, max(len(raw), 1), CHUNK):
        database.backup_chunks.insert_one({"backup_id": backup_id, "n": n // CHUNK, "data": Binary(raw[n:n + CHUNK])})
    meta = {
        "backup_id": backup_id, "created_at": now, "kind": kind, "actor": actor, "size_bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(), "counts": _counts(snap),
        "expires_at": now + timedelta(days=settings.BACKUP["RETENTION_DAYS"]),
    }
    database.backup_meta.insert_one(dict(meta))
    meta.pop("_id", None)
    log.info("backup %s created (%s bytes)", backup_id, len(raw))
    return meta


def list_backups():
    return list(mongo.db().backup_meta.find({}, {"_id": 0}).sort("created_at", -1))


def get_meta(backup_id):
    return mongo.db().backup_meta.find_one({"backup_id": backup_id}, {"_id": 0})


def read_blob(backup_id):
    chunks = mongo.db().backup_chunks.find({"backup_id": backup_id}).sort("n", 1)
    return b"".join(bytes(c["data"]) for c in chunks)


def prune_backups(now=None):
    """Delete snapshots older than the retention window. Returns how many were removed."""
    now = now or datetime.now(UTC)
    database = mongo.db()
    old = [m["backup_id"] for m in database.backup_meta.find({"expires_at": {"$lt": now}}, {"backup_id": 1})]
    for bid in old:
        database.backup_chunks.delete_many({"backup_id": bid})
        database.backup_meta.delete_one({"backup_id": bid})
    return len(old)


def backup_due(now=None):
    now = now or datetime.now(UTC)
    last = mongo.db().backup_meta.find_one({"kind": "scheduled"}, sort=[("created_at", -1)])
    if not last:
        return True
    created = last["created_at"]
    created = created if created.tzinfo else created.replace(tzinfo=UTC)
    return now - created >= timedelta(hours=settings.BACKUP["INTERVAL_HOURS"])


def run_scheduled(now=None):
    """Called by the worker every cycle: take the daily backup when due, then prune expired ones."""
    made = None
    if backup_due(now):
        made = create_backup("scheduled", "system")
    prune_backups(now)
    return made


class BackupError(Exception):
    pass


def restore_backup(backup_id):
    meta = get_meta(backup_id)
    if not meta:
        raise BackupError(f"backup {backup_id} not found (it may be older than {settings.BACKUP['RETENTION_DAYS']} days)")
    raw = read_blob(backup_id)
    if hashlib.sha256(raw).hexdigest() != meta["sha256"]:
        raise BackupError("backup is corrupted (checksum mismatch); refusing to restore")
    snap = json.loads(gzip.decompress(raw))
    safety = create_backup("pre-restore", "system")

    from bookings.models import Booking, GatewayOrder, Payment, Review, SlotLock
    from pandits.models import Pandit, Payout
    with transaction.atomic():
        Review.objects.all().delete()
        Payout.objects.all().delete()
        GatewayOrder.objects.all().delete()
        Payment.objects.all().delete()
        SlotLock.objects.all().delete()
        Booking.objects.all().delete()
        if "pandits" in snap["postgres"]:  # snapshots from before multi-Pandit support have none
            Pandit.objects.all().delete()
        for label, _model in _pg_models():
            for obj in serializers.deserialize("json", json.dumps(snap["postgres"].get(label, []))):
                obj.save()
        # bookings from a snapshot taken before multi-Pandit support need a Pandit
        import_module("bookings.migrations.0003_assign_existing_bookings").assign(apps, None)
        with connection.cursor() as cur:
            for sql in connection.ops.sequence_reset_sql(no_style(), [m for _, m in _pg_models()]):
                cur.execute(sql)
    database = mongo.db()
    for coll, docs in snap["mongo"].items():
        database[coll].delete_many({})
        if docs:
            database[coll].insert_many(json_util.loads(json.dumps(docs)))
    return {"restored": backup_id, "safety_backup": safety["backup_id"], "counts": meta["counts"]}
