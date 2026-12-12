from django.core.management.base import BaseCommand, CommandError

from bookings.models import Booking
from catalog import store
from core import handlers, search


class Command(BaseCommand):
    help = "Rebuild the Elasticsearch indices from MongoDB (pujas) and PostgreSQL (bookings)."

    def handle(self, *args, **opts):
        if not search.enabled():
            raise CommandError("ELASTICSEARCH_URL is not set")
        try:
            search.ensure_indices()
        except Exception as exc:  # noqa: BLE001
            raise CommandError(f"Elasticsearch is not reachable: {exc}") from exc
        n = 0
        for p in store.list_pujas(include_inactive=True):
            handlers.index_puja({"slug": p["slug"]})
            n += 1
        m = 0
        for order_id in Booking.objects.values_list("order_id", flat=True).iterator():
            handlers.index_booking({"order_id": order_id})
            m += 1
        self.stdout.write(f"reindexed {n} pujas and {m} bookings")
