from core import search

NEW = {
    "slug": "ganesh-puja", "name": "Ganesh Puja", "category": "puja", "description": "For new beginnings.",
    "duration_min": 90, "base_price": 1500, "materials": ["Modak", "Durva"], "tags": ["ganpati"],
    "packages": [{"key": "basic", "name": "Pandit only", "price": 1500}], "add_ons": [],
}


def test_list_and_filter(api):
    r = api.get("/api/v1/pujas")
    assert r.status_code == 200 and r.data["count"] == 5
    assert "created_at" not in r.data["results"][0]
    rituals = api.get("/api/v1/pujas?category=ritual").data["results"]
    assert {p["slug"] for p in rituals} == {"griha-pravesh", "rudrabhishek", "marriage-puja"}
    assert api.get("/api/v1/pujas?category=bogus").status_code == 400


def test_detail_has_packages_and_materials(api):
    p = api.get("/api/v1/pujas/satyanarayan-katha").data
    assert [x["key"] for x in p["packages"]] == ["basic", "full"]
    full = p["packages"][1]
    assert full["includes_materials"] and "Fresh flowers and garlands" in full["includes"]
    assert "Cotton cloth (vastra)" in full["includes"] and "Chandan and roli" in full["includes"]
    assert api.get("/api/v1/pujas/nope").status_code == 404
    assert api.get("/api/v1/pujas/BAD SLUG").status_code == 404


def test_search_falls_back_to_database(api):
    r = api.get("/api/v1/pujas?q=shiva")
    assert r.data["source"] == "database" and [p["slug"] for p in r.data["results"]] == ["rudrabhishek"]
    assert api.get("/api/v1/pujas?q=zzzz").data["count"] == 0
    assert api.get("/api/v1/pujas?q=" + "x" * 101).status_code == 400


def test_search_uses_elasticsearch_when_enabled(api, monkeypatch):
    monkeypatch.setattr(search, "enabled", lambda: True)
    monkeypatch.setattr(search, "search_ids", lambda kind, q, filters=None, size=20: ["rudrabhishek", "griha-pravesh"])
    r = api.get("/api/v1/pujas?q=shivv")
    assert r.data["source"] == "elasticsearch"
    assert [p["slug"] for p in r.data["results"]] == ["rudrabhishek", "griha-pravesh"]  # ES order kept


def test_search_survives_elasticsearch_outage(api, monkeypatch):
    monkeypatch.setattr(search, "enabled", lambda: True)

    def boom(*a, **k):
        raise ConnectionError("es down")
    monkeypatch.setattr(search, "search_ids", boom)
    r = api.get("/api/v1/pujas?q=shiva")
    assert r.status_code == 200 and r.data["source"] == "database" and r.data["count"] == 1


def test_festivals(api):
    assert "Diwali" in api.get("/api/v1/festivals").data["results"]


def test_admin_catalog_crud(admin_api, user_api, api):
    assert user_api.post("/api/v1/admin/pujas", NEW, format="json").status_code == 403
    r = admin_api.post("/api/v1/admin/pujas", NEW, format="json")
    assert r.status_code == 201 and api.get("/api/v1/pujas/ganesh-puja").status_code == 200
    assert admin_api.post("/api/v1/admin/pujas", NEW, format="json").status_code == 409
    r = admin_api.patch("/api/v1/admin/pujas/ganesh-puja", {"base_price": 1800, "active": False}, format="json")
    assert r.status_code == 200 and r.data["base_price"] == 1800
    assert api.get("/api/v1/pujas/ganesh-puja").status_code == 404  # hidden once inactive
    assert admin_api.patch("/api/v1/admin/pujas/ganesh-puja", {}, format="json").status_code == 400
    assert admin_api.patch("/api/v1/admin/pujas/missing", {"name": "x"}, format="json").status_code == 404


def test_admin_catalog_validation(admin_api):
    bad = {**NEW, "packages": [{"key": "a", "name": "x", "price": -5}]}
    assert admin_api.post("/api/v1/admin/pujas", bad, format="json").status_code == 400
    dup = {**NEW, "packages": [{"key": "basic", "name": "x", "price": 1}, {"key": "basic", "name": "y", "price": 2}]}
    assert admin_api.post("/api/v1/admin/pujas", dup, format="json").status_code == 400


def test_catalog_write_queues_search_index(admin_api, monkeypatch):
    from core import handlers, outbox
    from core.models import OutboxEvent
    admin_api.post("/api/v1/admin/pujas", NEW, format="json")
    assert OutboxEvent.objects.filter(kind="index_puja", payload__slug="ganesh-puja").exists()
    seen = []
    monkeypatch.setattr(search, "enabled", lambda: True)
    monkeypatch.setattr(search, "index_doc", lambda kind, i, body: seen.append((kind, i, body["name"])))
    monkeypatch.setattr(search, "delete_doc", lambda *a, **k: None)
    outbox.process(50)
    assert ("pujas", "ganesh-puja", "Ganesh Puja") in seen
    assert handlers  # imported
