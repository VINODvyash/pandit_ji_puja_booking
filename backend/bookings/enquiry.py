"""Customer enquiries ("ask Pandit Ji a question", muhurat, custom rituals). Stored in MongoDB; the pandit is
notified on WhatsApp and the customer gets an acknowledgement."""
import uuid
from datetime import UTC, datetime

from django.conf import settings
from rest_framework import serializers

from accounts.serializers import PhoneField
from core import mongo, outbox
from core.errors import not_found

STATUSES = ["new", "contacted", "closed"]


class EnquirySerializer(serializers.Serializer):
    name = serializers.CharField(min_length=2, max_length=80)
    phone = PhoneField(max_length=20)
    email = serializers.EmailField(required=False, allow_blank=True)
    puja = serializers.RegexField(r"^[a-z0-9-]{2,60}$", required=False, allow_blank=True)
    preferred_date = serializers.DateField(required=False, allow_null=True)
    message = serializers.CharField(min_length=5, max_length=1000)
    captcha_id = serializers.CharField(max_length=64, required=False)
    captcha_answer = serializers.CharField(max_length=20, required=False)


class EnquiryUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(STATUSES, required=False)
    note = serializers.CharField(max_length=500, required=False, allow_blank=True)


def _public(doc):
    return {k: v for k, v in doc.items() if k != "_id"}


def create(data, user=None):
    from catalog import store
    puja = store.get_puja(data["puja"]) if data.get("puja") else None
    doc = {
        "enquiry_id": uuid.uuid4().hex[:12], "name": data["name"], "phone": data["phone"],
        "email": data.get("email") or "", "puja_slug": puja["slug"] if puja else "",
        "puja_name": puja["name"] if puja else "",
        "preferred_date": data["preferred_date"].isoformat() if data.get("preferred_date") else "",
        "message": data["message"], "status": "new", "note": "", "user_id": user.pk if user else None,
        "created_at": datetime.now(UTC),
    }
    mongo.db().enquiries.insert_one(dict(doc))
    topic = f" about {doc['puja_name']}" if doc["puja_name"] else ""
    when = f"\nPreferred date: {doc['preferred_date']}" if doc["preferred_date"] else ""
    outbox.enqueue("whatsapp", {"to": "+" + settings.PANDIT["WHATSAPP"], "event": "enquiry_received", "text": (
        f"New enquiry{topic} ({doc['enquiry_id']})\nFrom: {doc['name']}, {doc['phone']}{when}\n{doc['message']}")},
        dedupe_key=f"enq:{doc['enquiry_id']}:owner")
    outbox.enqueue("whatsapp", {"to": doc["phone"], "event": "enquiry_ack", "text": (
        f"Namaste {doc['name']}, thank you for your enquiry{topic}. Pandit Ji will contact you shortly. "
        f"Reference: {doc['enquiry_id']}")}, dedupe_key=f"enq:{doc['enquiry_id']}:customer")
    return _public(doc)


def list_all(status=None, limit=200):
    q = {"status": status} if status else {}
    return [_public(d) for d in mongo.db().enquiries.find(q).sort("created_at", -1).limit(limit)]


def update(enquiry_id, changes):
    res = mongo.db().enquiries.find_one_and_update({"enquiry_id": enquiry_id}, {"$set": changes}, return_document=True)
    if not res:
        raise not_found("Enquiry not found")
    return _public(res)
