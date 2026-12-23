"""Bookings made before multi-Pandit support belonged to the one configured Pandit: keep them that way."""
from django.conf import settings
from django.db import migrations

from core.phone import normalize_phone


def assign(apps, schema_editor):
    Booking = apps.get_model("bookings", "Booking")
    if not Booking.objects.exists():
        return
    Pandit = apps.get_model("pandits", "Pandit")
    SlotLock = apps.get_model("bookings", "SlotLock")
    from catalog.seed_data import PUJAS

    slugs = {p["slug"] for p in PUJAS} | set(Booking.objects.values_list("puja_slug", flat=True))
    phone = normalize_phone(settings.PANDIT["PHONE"]) or settings.PANDIT["PHONE"][:16]
    pandit, _ = Pandit.objects.get_or_create(
        phone=phone, defaults={"name": settings.PANDIT["NAME"], "expertise": sorted(slugs)})
    Booking.objects.filter(pandit__isnull=True).update(pandit=pandit)
    SlotLock.objects.filter(booking__isnull=False, pandit__isnull=True).update(pandit=pandit)


class Migration(migrations.Migration):
    dependencies = [("bookings", "0002_gatewayorder_booking_pandit_payment_gateway_order_id_and_more"),
                    ("pandits", "0001_initial")]
    operations = [migrations.RunPython(assign, migrations.RunPython.noop)]
