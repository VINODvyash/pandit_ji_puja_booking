"""Runs against a real Elasticsearch (CI service container, or locally via docker compose).
Skipped unless TEST_ELASTICSEARCH_URL is set."""
import os
import uuid

import pytest
from django.core.management import call_command

from core import outbox, search

from .conftest import book, future_date

URL = os.environ.get("TEST_ELASTICSEARCH_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_ELASTICSEARCH_URL not set")


@pytest.fixture(autouse=True)
def live_es(monkeypatch, settings):
    settings.ELASTICSEARCH_URL = URL
    settings.ELASTICSEARCH_INDEX_PREFIX = f"test-{uuid.uuid4().hex[:8]}"
    monkeypatch.setattr(search, "enabled", lambda: True)  # undo the global "disabled" test fixture
    search._es = None
    yield
    try:
        for kind in ("pujas", "bookings"):
            search.client().indices.delete(index=search.index_name(kind), ignore_unavailable=True)
    finally:
        search._es = None


def test_reindex_and_typo_tolerant_search(api):
    call_command("reindex")
    r = api.get("/api/v1/pujas?q=rudrabhishk")  # typo
    assert r.data["source"] == "elasticsearch"
    assert r.data["results"][0]["slug"] == "rudrabhishek"
    assert api.get("/api/v1/pujas?q=bilva").data["results"][0]["slug"] == "rudrabhishek"  # matches materials
    assert api.get("/api/v1/pujas?q=wedding").data["results"][0]["slug"] == "marriage-puja"  # matches tags
    assert api.get("/api/v1/pujas?q=diya&category=ritual").data["source"] == "elasticsearch"


def test_catalog_changes_are_indexed_through_the_outbox(api, admin_api):
    call_command("reindex")
    body = {"slug": "ganesh-puja", "name": "Ganesh Puja", "category": "puja", "description": "New beginnings.",
            "duration_min": 90, "base_price": 1500, "tags": ["ganpati"],
            "packages": [{"key": "basic", "name": "Pandit only", "price": 1500}]}
    assert admin_api.post("/api/v1/admin/pujas", body, format="json").status_code == 201
    outbox.process(50)
    assert api.get("/api/v1/pujas?q=ganpati").data["results"][0]["slug"] == "ganesh-puja"
    admin_api.patch("/api/v1/admin/pujas/ganesh-puja", {"active": False}, format="json")
    outbox.process(50)
    assert api.get("/api/v1/pujas?q=ganpati").data["count"] == 0


def test_admin_booking_search(api, admin_api):
    r = book(api, customer={"name": "Priyanka Choudhary", "phone": "9000011111"}, date=future_date(8))
    outbox.process(50)
    res = admin_api.get("/api/v1/admin/bookings?q=Priyanka")
    assert res.data["source"] == "elasticsearch" and res.data["results"][0]["order_id"] == r.data["order_id"]
    assert admin_api.get("/api/v1/admin/bookings?q=Priyanka Choudry").data["count"] == 1  # fuzzy
