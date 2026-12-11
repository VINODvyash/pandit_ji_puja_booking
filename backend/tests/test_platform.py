from django.core.cache import cache
from rest_framework.throttling import SimpleRateThrottle


def test_health_and_ready(api):
    assert api.get("/health").data == {"status": "ok"}
    r = api.get("/ready")
    assert r.status_code == 200 and r.data["checks"] == {"postgres": "ok", "mongodb": "ok", "elasticsearch": "disabled"}


def test_ready_reports_degraded_when_mongo_down(api, monkeypatch):
    from core import mongo

    def boom():
        raise ConnectionError("x")
    monkeypatch.setattr(mongo, "ping", boom)
    r = api.get("/ready")
    assert r.status_code == 503 and r.data["checks"]["mongodb"] == "down"


def test_meta_exposes_rules_but_no_secrets(api):
    r = api.get("/api/v1/meta").data
    assert r["rules"]["advance_percent"] == 30 and r["payment"]["upi_id"]
    assert "SECRET" not in str(r).upper()


def test_rate_limit_returns_429(api, monkeypatch):
    cache.clear()
    monkeypatch.setitem(SimpleRateThrottle.THROTTLE_RATES, "captcha", "2/min")
    assert [api.get("/api/v1/captcha").status_code for _ in range(3)] == [200, 200, 429]


def test_errors_use_one_json_shape(api):
    r = api.post("/api/v1/quote", {}, format="json")
    assert r.status_code == 400 and set(r.data["error"]) >= {"code", "message"}
    assert api.get("/api/v1/nope").status_code == 404


def test_openapi_schema_builds(api):
    r = api.get("/api/schema/")
    assert r.status_code == 200
