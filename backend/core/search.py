"""Elasticsearch search layer. Optional: with ELASTICSEARCH_URL empty every function reports 'disabled'
and callers fall back to database queries. MongoDB/Postgres stay the source of truth; ES only returns ids."""
import logging

from django.conf import settings

log = logging.getLogger(__name__)
_es = None


def enabled():
    return bool(settings.ELASTICSEARCH_URL)


def client():
    global _es
    if _es is None:
        from elasticsearch import Elasticsearch
        _es = Elasticsearch(settings.ELASTICSEARCH_URL, request_timeout=5, max_retries=1, retry_on_timeout=True)
    return _es


def index_name(kind):
    return f"{settings.ELASTICSEARCH_INDEX_PREFIX}-{kind}"


_MAPPINGS = {
    "pujas": {"properties": {
        "slug": {"type": "keyword"}, "name": {"type": "text", "fields": {"raw": {"type": "keyword"}}},
        "category": {"type": "keyword"}, "description": {"type": "text"}, "tags": {"type": "text"},
        "materials": {"type": "text"}, "active": {"type": "boolean"}}},
    "bookings": {"properties": {
        "order_id": {"type": "keyword"}, "customer_name": {"type": "text"}, "customer_phone": {"type": "keyword"},
        "puja_name": {"type": "text"}, "city": {"type": "text"}, "status": {"type": "keyword"},
        "date": {"type": "date", "format": "yyyy-MM-dd"}}},
}


def ensure_indices():
    for kind, mapping in _MAPPINGS.items():
        if not client().indices.exists(index=index_name(kind)):
            client().indices.create(index=index_name(kind), mappings=mapping)


def index_doc(kind, doc_id, body):
    ensure_indices()
    client().index(index=index_name(kind), id=doc_id, document=body, refresh="wait_for")


def delete_doc(kind, doc_id):
    client().delete(index=index_name(kind), id=doc_id, ignore_unavailable=True, refresh="wait_for")


def search_ids(kind, query, filters=None, size=20):
    """Return ids ranked by relevance. Raises if ES is unreachable so callers can fall back."""
    ensure_indices()
    fields = {"pujas": ["name^3", "tags^2", "description", "materials"],
              "bookings": ["order_id^4", "customer_name^3", "customer_phone^3", "puja_name", "city"]}[kind]
    body = {"bool": {"must": [{"multi_match": {"query": query, "fields": fields, "fuzziness": "AUTO",
                                               "operator": "or"}}],
                     "filter": [{"term": {k: v}} for k, v in (filters or {}).items()]}}
    res = client().search(index=index_name(kind), query=body, size=size, _source=False)
    return [h["_id"] for h in res["hits"]["hits"]]


def healthy():
    try:
        return bool(client().ping())
    except Exception:  # noqa: BLE001
        return False
