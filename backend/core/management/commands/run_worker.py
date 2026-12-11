import logging
import signal
import time

from django.core.management.base import BaseCommand

from bookings import services
from core import outbox

log = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Background worker: expires unpaid holds, queues reminders and delivers outbox jobs (WhatsApp, history, search)."

    def add_arguments(self, parser):
        parser.add_argument("--interval", type=int, default=15)
        parser.add_argument("--once", action="store_true")

    def handle(self, *args, **opts):
        stop = {"now": False}
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, lambda *_: stop.update(now=True))
        self.stdout.write("worker started")
        while not stop["now"]:
            try:
                services.expire_stale()
                services.queue_reminders()
                outbox.process(50)
            except Exception:  # noqa: BLE001 - keep the worker alive
                log.exception("worker cycle failed")
            if opts["once"]:
                break
            for _ in range(opts["interval"]):
                if stop["now"]:
                    break
                time.sleep(1)
        self.stdout.write("worker stopped")
