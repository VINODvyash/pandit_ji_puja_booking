from django.db import connection
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from . import mongo, search


@api_view(["GET"])
@permission_classes([AllowAny])
@throttle_classes([])
def health(request):
    return Response({"status": "ok"})


@api_view(["GET"])
@permission_classes([AllowAny])
@throttle_classes([])
def ready(request):
    checks = {}
    try:
        with connection.cursor() as c:
            c.execute("select 1")
        checks["postgres"] = "ok"
    except Exception:  # noqa: BLE001
        checks["postgres"] = "down"
    try:
        mongo.ping()
        checks["mongodb"] = "ok"
    except Exception:  # noqa: BLE001
        checks["mongodb"] = "down"
    checks["elasticsearch"] = ("ok" if search.healthy() else "down") if search.enabled() else "disabled"
    # Postgres and MongoDB are required; search is optional because the API falls back to DB queries.
    ok = checks["postgres"] == "ok" and checks["mongodb"] == "ok"
    return Response({"status": "ok" if ok else "degraded", "checks": checks}, status=200 if ok else 503)
