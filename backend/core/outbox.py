import logging
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import OutboxEvent

log = logging.getLogger(__name__)
DEFAULT_MAX = 8
REFUND_MAX = 30  # backoff is capped at 1h, so about a day of retries


def enqueue(kind, payload, dedupe_key=None):
    """Queue a job inside the caller's transaction. Duplicate dedupe_keys are ignored."""
    try:
        with transaction.atomic():
            ev = OutboxEvent.objects.create(kind=kind, payload=payload, dedupe_key=dedupe_key)
    except IntegrityError:
        return None
    if settings.OUTBOX_INLINE:
        transaction.on_commit(lambda: _safe_process(5))
    return ev


def requeue(dedupe_key):
    """Give a job that exhausted its retries another run."""
    OutboxEvent.objects.filter(dedupe_key=dedupe_key).update(
        status=OutboxEvent.Status.PENDING, attempts=0, next_attempt_at=timezone.now())
    if settings.OUTBOX_INLINE:
        transaction.on_commit(lambda: _safe_process(5))


def _safe_process(limit):
    try:
        process(limit)
    except Exception:  # noqa: BLE001 - never break a request because of side effects
        log.exception("outbox processing failed")


def _handler(kind):
    from . import handlers
    return {
        OutboxEvent.Kind.HISTORY: handlers.write_history,
        OutboxEvent.Kind.INDEX_PUJA: handlers.index_puja,
        OutboxEvent.Kind.INDEX_BOOKING: handlers.index_booking,
        OutboxEvent.Kind.WHATSAPP: handlers.send_whatsapp,
        OutboxEvent.Kind.REFUND: handlers.send_refund,
    }[kind]


def process(limit=20):
    """Deliver due jobs. Each job is claimed with SELECT ... FOR UPDATE SKIP LOCKED so several
    processes (request threads and the worker) never deliver the same job twice."""
    done = 0
    for _ in range(limit):
        with transaction.atomic():
            ev = (OutboxEvent.objects.select_for_update(skip_locked=True)
                  .filter(status=OutboxEvent.Status.PENDING, next_attempt_at__lte=timezone.now())
                  .order_by("id").first())
            if ev is None:
                break
            try:
                _handler(ev.kind)(ev.payload)
            except Exception as exc:  # noqa: BLE001
                ev.attempts += 1
                ev.last_error = f"{type(exc).__name__}: {exc}"[:1000]
                limit_attempts = {"whatsapp": settings.WHATSAPP["MAX_ATTEMPTS"], "refund": REFUND_MAX}.get(ev.kind, DEFAULT_MAX)
                if ev.attempts >= limit_attempts or getattr(exc, "permanent", False):
                    ev.status = OutboxEvent.Status.FAILED
                    if ev.kind == OutboxEvent.Kind.REFUND:
                        from bookings.payments import refund_gave_up
                        refund_gave_up(ev.payload["payment_id"])
                else:
                    ev.next_attempt_at = timezone.now() + timedelta(seconds=min(30 * 2 ** (ev.attempts - 1), 3600))
                ev.save(update_fields=["attempts", "last_error", "status", "next_attempt_at"])
                log.warning("outbox %s #%s failed (%s): %s", ev.kind, ev.pk, ev.attempts, ev.last_error)
            else:
                ev.status = OutboxEvent.Status.DONE
                ev.processed_at = timezone.now()
                ev.save(update_fields=["status", "processed_at"])
                done += 1
    return done
