"""Online payment rules. Money is only ever recorded from data Razorpay itself confirms (a signed webhook or a
server-to-server fetch), never from what the browser claims. Every entry point is safe to repeat."""
import logging
from datetime import UTC, datetime, timedelta

from django.db import transaction
from django.db.models import F, Q

from core import outbox
from core.errors import ApiError, bad_request, conflict
from pandits.models import Payout

from . import gateway, notify, services
from .models import Booking, GatewayOrder, Payment, SlotLock

log = logging.getLogger(__name__)
RECONCILE_DAYS = 3


def amount_due(b, kind):
    """Rupees payable now for this kind of payment, or raise."""
    if kind == Payment.Kind.ADVANCE:
        if b.status == Booking.Status.EXPIRED or (
                b.status == Booking.Status.PENDING_PAYMENT and b.hold_expires_at <= datetime.now(UTC)):
            raise conflict("booking_expired", "This booking expired. Please book again.")
        if b.status != Booking.Status.PENDING_PAYMENT:
            raise conflict("not_awaiting_advance", f"No advance is due while the booking is {b.status}")
        return b.advance_amount
    if b.status not in (Booking.Status.CONFIRMED, Booking.Status.COMPLETED) or b.total - b.paid_amount <= 0:
        raise conflict("no_balance_due", "There is no balance due on this booking")
    return b.total - b.paid_amount


def _unavailable(exc):
    log.error("payment gateway call failed: %s", exc)
    return ApiError(502, "gateway_unavailable", "The payment service is not responding. Please try again in a minute.")


def start_checkout(booking, kind):
    """Return (GatewayOrder, seconds_left_or_None). Reuses the open order so one booking does not pile up orders."""
    booking.refresh_from_db()
    amount = amount_due(booking, kind)
    go = booking.gateway_orders.filter(kind=kind, amount=amount, paid=False).order_by("-id").first()
    if go is None:
        try:
            order = gateway.create_order(amount * 100, f"{booking.order_id}-{kind}",
                                         {"booking": booking.order_id, "kind": kind})
        except gateway.GatewayError as exc:
            raise _unavailable(exc) from exc
        go = GatewayOrder.objects.create(booking=booking, kind=kind, amount=amount, order_ref=order["id"])
    left = None
    if kind == Payment.Kind.ADVANCE:
        left = max(int((booking.hold_expires_at - datetime.now(UTC)).total_seconds()), 1)
    return go, left


def confirm_checkout(booking, order_ref, payment_id, signature):
    """Called by the browser after Razorpay Checkout succeeds. Returns False if the result is still pending."""
    go = booking.gateway_orders.filter(order_ref=order_ref).first()
    if go is None or not gateway.valid_checkout_signature(order_ref, payment_id, signature):
        raise bad_request("invalid_signature", "The payment could not be verified")
    try:
        return settle(go, gateway.fetch_payment(payment_id))
    except gateway.GatewayError as exc:
        log.warning("could not fetch payment %s, webhook or worker will finish it: %s", payment_id, exc)
        return False


def settle(go, payment):
    """Take a payment object from Razorpay, capture it if needed and record it. True once recorded."""
    if payment.get("order_id") != go.order_ref or payment.get("currency") != "INR" \
            or payment.get("amount") != go.amount * 100:
        log.error("payment %s does not match gateway order %s; ignored", payment.get("id"), go.order_ref)
        return False
    if payment.get("status") == "authorized":
        try:
            payment = gateway.capture(payment["id"], go.amount * 100)
        except gateway.GatewayError:
            payment = gateway.fetch_payment(payment["id"])  # it may have been captured meanwhile
            if payment.get("status") != "captured":
                raise
    if payment.get("status") != "captured":
        return False
    record_capture(go, payment["id"])
    return True


def record_capture(go, payment_id):
    with transaction.atomic():
        b = Booking.objects.select_for_update().get(pk=go.booking_id)
        if Payment.objects.filter(utr=payment_id).exists():
            return  # webhook, browser and worker may all report the same payment
        p = Payment.objects.create(booking=b, kind=go.kind, amount=go.amount, utr=payment_id, method="razorpay",
                                   gateway_order_id=go.order_ref, status=Payment.Status.VERIFIED,
                                   verified_at=datetime.now(UTC))
        GatewayOrder.objects.filter(pk=go.pk).update(paid=True)
        services.record(b, "payment_verified", "gateway", {"payment": p.pk, "amount": p.amount, "kind": p.kind})
        if go.kind == Payment.Kind.ADVANCE:
            _apply_advance(b, p)
        else:
            _apply_balance(b, p)


def _set_aside_manual(b, online):
    """The customer paid online but had also sent a manual UTR: the owner must check the bank for that money."""
    for manual in b.payments.filter(kind=online.kind, status=Payment.Status.SUBMITTED):
        manual.status, manual.refund_status = Payment.Status.REJECTED, Payment.Refund.MANUAL
        manual.note = "also paid online: return this money if it arrived"
        manual.save(update_fields=["status", "refund_status", "note"])
        notify.check_manual_payment(b, manual)


def _apply_advance(b, p):
    held = b.status in (Booking.Status.PENDING_PAYMENT, Booking.Status.PAYMENT_SUBMITTED) \
        and SlotLock.objects.filter(booking=b).exists()
    if held:
        SlotLock.objects.filter(booking=b).update(expires_at=None)
    elif not (b.status in (Booking.Status.PENDING_PAYMENT, Booking.Status.EXPIRED) and services.reacquire_slot(b)):
        # paid twice, paid after cancelling, or paid so late that the time has gone to someone else
        request_refund(p, "booking could not be confirmed")
        if b.status == Booking.Status.EXPIRED:
            notify.paid_but_slot_gone(b, p)
        return
    _set_aside_manual(b, p)
    b.status, b.hold_expires_at = Booking.Status.CONFIRMED, None
    b.paid_amount += p.amount
    b.save(update_fields=["status", "hold_expires_at", "paid_amount", "updated_at"])
    services.record(b, "confirmed", "gateway")
    notify.booking_confirmed(b)


def _apply_balance(b, p):
    payable = b.status in (Booking.Status.CONFIRMED, Booking.Status.COMPLETED)
    if not payable or p.amount > b.total - b.paid_amount:
        request_refund(p, "nothing left to pay")
        return
    _set_aside_manual(b, p)
    b.paid_amount += p.amount
    b.save(update_fields=["paid_amount", "updated_at"])
    notify.balance_received(b)


def record_cash(booking, collected_by_pandit, admin):
    """The owner notes that the balance was paid in cash, so the customer is not asked for it again."""
    with transaction.atomic():
        b = Booking.objects.select_for_update().get(pk=booking.pk)
        amount = amount_due(b, Payment.Kind.BALANCE)
        if b.payments.filter(kind=Payment.Kind.BALANCE, status=Payment.Status.SUBMITTED).exists():
            raise conflict("payment_pending", "Verify or reject the waiting balance payment first")
        if collected_by_pandit and not b.pandit:
            raise conflict("no_pandit", "This booking has no Pandit")
        p = Payment.objects.create(
            booking=b, kind=Payment.Kind.BALANCE, amount=amount, method="cash", utr=f"CASH-{b.pk}-{b.payments.count()}",
            status=Payment.Status.VERIFIED, verified_at=datetime.now(UTC), verified_by=admin)
        b.paid_amount += amount
        b.save(update_fields=["paid_amount", "updated_at"])
        if collected_by_pandit:
            Payout.objects.create(pandit=b.pandit, booking=b, amount=amount, method=Payout.Method.CASH_COLLECTED,
                                  reference=b.order_id, created_by=admin)
        services.record(b, "payment_verified", f"admin:{admin.pk}", {"payment": p.pk, "amount": amount, "method": "cash"})
        notify.balance_received(b)
    return b


# ---------------------------------------------------------------- refunds
def request_refund(p, reason):
    """Queue a full refund. Gateway payments go back automatically; manual UPI ones are flagged for the owner."""
    if p.status != Payment.Status.VERIFIED or p.refund_status not in ("", Payment.Refund.FAILED):
        return
    if p.method != "razorpay":
        p.refund_status = Payment.Refund.MANUAL
        p.save(update_fields=["refund_status"])
        return
    if p.refund_status == Payment.Refund.FAILED:
        p.refund_attempt += 1  # a new idempotency key for a deliberate retry
    p.refund_status, p.note = Payment.Refund.PENDING, reason[:200]
    p.save(update_fields=["refund_status", "refund_attempt", "note"])
    _queue_refund(p)


def _refund_key(p):
    return f"refund:{p.utr}:{p.refund_attempt}"


def _queue_refund(p):
    outbox.enqueue("refund", {"payment_id": p.pk}, dedupe_key=_refund_key(p))


def admin_refund(payment_id):
    with transaction.atomic():
        p = Payment.objects.select_for_update().select_related("booking").get(pk=payment_id)
        b = Booking.objects.select_for_update().get(pk=p.booking_id)
        if p.refund_status == Payment.Refund.MANUAL:  # the owner has dealt with the money himself
            p.refund_status = Payment.Refund.PROCESSED
            p.save(update_fields=["refund_status"])
        elif p.status != Payment.Status.VERIFIED:
            raise conflict("not_refundable", "Only verified payments can be refunded")
        # a refund already started can be retried on any booking; a new one needs a cancelled booking
        elif p.refund_status == "" and b.status != Booking.Status.CANCELLED:
            raise conflict("not_cancelled", "Cancel the booking before refunding its payments")
        elif p.method == "razorpay" and p.refund_status == Payment.Refund.PENDING:
            # the earlier job ran out of retries; same idempotency key, so this cannot refund twice
            outbox.requeue(_refund_key(p))
        elif p.refund_status in ("", Payment.Refund.FAILED):
            request_refund(p, "refunded by admin")
        else:
            raise conflict("refund_exists", f"Refund is already {p.refund_status}")
        services.record(b, "refund_requested", "admin", {"payment": p.pk})


def send_refund(payment_pk):
    """Outbox job. Temporary errors raise (and are retried); permanent ones alert the owner."""
    p = Payment.objects.select_related("booking").filter(pk=payment_pk).first()
    if p is None or p.refund_status != Payment.Refund.PENDING:
        return
    try:
        res = gateway.refund(p.utr, p.amount * 100, f"refund-{p.utr}-{p.refund_attempt}")
    except gateway.GatewayError as exc:
        if not exc.permanent:
            raise
        log.error("refund for payment %s failed: %s", p.utr, exc)
        _set_refund(p.pk, Payment.Refund.FAILED)
        notify.refund_failed(p.booking, p)
        return
    done = res.get("status") == "processed"
    _set_refund(p.pk, Payment.Refund.PROCESSED if done else Payment.Refund.PROCESSING, res.get("id", ""))


def refund_gave_up(payment_pk):
    """Retries ran out. The status stays pending so a retry reuses the same idempotency key."""
    p = Payment.objects.select_related("booking").filter(pk=payment_pk).first()
    if p and p.refund_status == Payment.Refund.PENDING:
        notify.refund_failed(p.booking, p)


def _set_refund(pk, status, refund_id=""):
    # never move a finished refund backwards (the webhook can arrive before the API call returns)
    qs = Payment.objects.filter(pk=pk).exclude(refund_status=Payment.Refund.PROCESSED)
    qs.update(refund_status=status, **({"refund_id": refund_id} if refund_id else {}))


# ---------------------------------------------------------------- webhook and reconciliation
def handle_webhook(event):
    name = event.get("event", "")
    payload = event.get("payload") or {}
    if name in ("payment.captured", "payment.authorized", "order.paid"):
        payment = (payload.get("payment") or {}).get("entity") or {}
        go = GatewayOrder.objects.filter(order_ref=payment.get("order_id") or "-").first()
        if go:
            settle(go, payment)
    elif name in ("refund.processed", "refund.failed"):
        refund = (payload.get("refund") or {}).get("entity") or {}
        p = Payment.objects.select_related("booking").filter(utr=refund.get("payment_id") or "-").first()
        if p is None or refund.get("amount") != p.amount * 100:
            return
        stale = bool(p.refund_id) and (refund.get("id") != p.refund_id or p.refund_status == Payment.Refund.PENDING)
        if name == "refund.processed":
            _set_refund(p.pk, Payment.Refund.PROCESSED, refund.get("id", ""))
        elif not stale and p.refund_status != Payment.Refund.FAILED:
            _set_refund(p.pk, Payment.Refund.FAILED, refund.get("id", ""))
            notify.refund_failed(p.booking, p)


def reconcile(now=None, limit=20):
    """Worker safety net for lost webhooks and closed browser tabs: ask Razorpay about unpaid orders."""
    if not gateway.enabled():
        return 0
    now = now or datetime.now(UTC)
    fresh = Q(created_at__gt=now - timedelta(hours=1), checked_at__lt=now - timedelta(minutes=2))
    stale = Q(checked_at__lt=now - timedelta(hours=1))
    qs = GatewayOrder.objects.filter(paid=False, created_at__gt=now - timedelta(days=RECONCILE_DAYS),
                                     created_at__lt=now - timedelta(minutes=1))
    found = 0
    for go in qs.filter(Q(checked_at__isnull=True) | fresh | stale).order_by(F("checked_at").asc(nulls_first=True), "id")[:limit]:
        GatewayOrder.objects.filter(pk=go.pk).update(checked_at=now)
        try:
            for payment in gateway.order_payments(go.order_ref):
                if payment.get("status") in ("authorized", "captured"):
                    found += settle(go, payment)
        except Exception:  # noqa: BLE001 - one bad order must not stop expiry, messages and backups
            log.warning("reconcile of %s failed", go.order_ref, exc_info=True)
    return found
