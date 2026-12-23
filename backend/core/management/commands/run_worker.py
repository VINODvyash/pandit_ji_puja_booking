import logging
import signal
import time

from django.core.management.base import BaseCommand

from bookings import payments, services
from core import backup, outbox

log = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Background worker: expires holds, queues reminders, delivers outbox jobs, takes the daily backup."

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
                payments.reconcile()  # before expiry, so a paid booking is never released
                services.expire_stale()
                services.queue_reminders()
                outbox.process(50)
                backup.run_scheduled()
            except Exception:  # noqa: BLE001 - keep the worker alive
                log.exception("worker cycle failed")
            if opts["once"]:
                break
            for _ in range(opts["interval"]):
                if stop["now"]:
                    break
                time.sleep(1)
        self.stdout.write("worker stopped")
