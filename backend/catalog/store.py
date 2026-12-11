"""Catalog persistence in MongoDB (flexible puja documents) plus search with Elasticsearch/DB fallback."""
import logging
import re
from datetime import UTC, datetime

from core import mongo, outbox, search

log = logging.getLogger(__name__)
PROJECTION = {"_id": 0}


def list_pujas(category=None, include_inactive=False):
    q = {}
    if category:
        q["category"] = category
    if not include_inactive:
        q["active"] = True
    return list(mongo.db().pujas.find(q, PROJECTION).sort([("sort_order", 1), ("name", 1)]))


def get_puja(slug, include_inactive=False):
    q = {"slug": slug}
    if not include_inactive:
        q["active"] = True
    return mongo.db().pujas.find_one(q, PROJECTION)


def list_festivals():
    return [f["name"] for f in mongo.db().festivals.find({}, {"_id": 0, "name": 1}).sort("name", 1)]


def save_puja(doc, replace=True):
    now = datetime.now(UTC)
    doc = {**doc, "updated_at": now}
    if replace:
        mongo.db().pujas.replace_one({"slug": doc["slug"]}, {**doc, "created_at": now}, upsert=True)
    else:
        mongo.db().pujas.update_one({"slug": doc["slug"]}, {"$set": doc})
    outbox.enqueue("index_puja", {"slug": doc["slug"]})


def search_pujas(q, category=None):
    """Elasticsearch when available (typo tolerant, ranked); otherwise a MongoDB regex fallback.
    Returns (docs, source)."""
    q = (q or "").strip()
    if not q:
        return list_pujas(category), "database"
    if search.enabled():
        try:
            ids = search.search_ids("pujas", q, {"active": True, **({"category": category} if category else {})})
            by_slug = {p["slug"]: p for p in mongo.db().pujas.find({"slug": {"$in": ids}, "active": True}, PROJECTION)}
            return [by_slug[i] for i in ids if i in by_slug], "elasticsearch"
        except Exception:  # noqa: BLE001
            log.warning("Elasticsearch unavailable, using database search", exc_info=True)
    rx = {"$regex": re.escape(q), "$options": "i"}
    flt = {"active": True, "$or": [{"name": rx}, {"description": rx}, {"tags": rx}, {"materials": rx}]}
    if category:
        flt["category"] = category
    return list(mongo.db().pujas.find(flt, PROJECTION).sort([("sort_order", 1)])), "database"


def es_document(puja):
    return {k: puja.get(k) for k in ("slug", "name", "category", "description", "tags", "materials", "active")}
