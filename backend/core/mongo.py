"""MongoDB access. The catalog (flexible documents) and the booking history live here."""
import logging
import threading

from django.conf import settings
from pymongo import ASCENDING, DESCENDING, MongoClient

log = logging.getLogger(__name__)
_lock = threading.Lock()
_client = None
_indexed = set()


def client():
    global _client
    with _lock:
        if _client is None:
            _client = MongoClient(settings.MONGODB_URI, serverSelectionTimeoutMS=3000, tz_aware=True)
        return _client


def db():
    database = client()[settings.MONGODB_DB]
    if settings.MONGODB_DB not in _indexed:
        database.pujas.create_index([("slug", ASCENDING)], unique=True)
        database.pujas.create_index([("category", ASCENDING), ("sort_order", ASCENDING)])
        database.festivals.create_index([("name", ASCENDING)], unique=True)
        database.booking_events.create_index([("order_id", ASCENDING), ("at", DESCENDING)])
        database.booking_events.create_index([("event_id", ASCENDING)], unique=True)
        database.enquiries.create_index([("created_at", DESCENDING)])
        database.enquiries.create_index([("enquiry_id", ASCENDING)], unique=True)
        database.backup_meta.create_index([("backup_id", ASCENDING)], unique=True)
        database.backup_meta.create_index([("kind", ASCENDING), ("created_at", DESCENDING)])
        database.backup_chunks.create_index([("backup_id", ASCENDING), ("n", ASCENDING)])
        _indexed.add(settings.MONGODB_DB)
    return database


def reset_for_tests():
    global _indexed
    client().drop_database(settings.MONGODB_DB)
    _indexed = set()


def ping():
    client().admin.command("ping")
