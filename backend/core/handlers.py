"""Delivery functions run by the outbox. Each must be idempotent (a retry may repeat it)."""
from datetime import UTC, datetime

from . import mongo, search


def write_history(p):
    at = datetime.fromisoformat(p["at"]).astimezone(UTC)
    mongo.db().booking_events.update_one(
        {"event_id": p["event_id"]},
        {"$setOnInsert": {"event_id": p["event_id"], "order_id": p["order_id"], "event": p["event"],
                          "actor": p.get("actor"), "data": p.get("data", {}), "at": at}},
        upsert=True)


def index_puja(p):
    if not search.enabled():
        return
    from catalog import store
    puja = store.get_puja(p["slug"], include_inactive=True)
    if puja is None:
        search.delete_doc("pujas", p["slug"])
    else:
        search.index_doc("pujas", p["slug"], store.es_document(puja))


def index_booking(p):
    if not search.enabled():
        return
    from bookings.models import Booking
    b = Booking.objects.filter(order_id=p["order_id"]).first()
    if b is not None:
        search.index_doc("bookings", b.order_id, {
            "order_id": b.order_id, "customer_name": b.customer_name, "customer_phone": b.customer_phone,
            "puja_name": b.puja_name, "city": b.city, "status": b.status, "date": b.date.isoformat()})


def send_refund(p):
    from bookings import payments
    payments.send_refund(p["payment_id"])


def send_whatsapp(p):
    from bookings import whatsapp
    try:
        whatsapp.send(p["to"], p["text"], p.get("template"))
    except whatsapp.SendError as exc:
        raise exc


