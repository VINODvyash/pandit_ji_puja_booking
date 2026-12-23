"""WhatsApp notification texts. Each message is queued in the outbox inside the booking transaction."""
import uuid
from urllib.parse import quote

from django.conf import settings

from core import outbox
from core.phone import digits
from core.timeutil import fmt_ist

from . import gateway


def _money(n):
    return f"Rs {n:,}"


def maps_url(b):
    if b.latitude is not None and b.longitude is not None:
        return f"https://www.google.com/maps?q={b.latitude},{b.longitude}"
    q = ", ".join(x for x in [b.address_line1, b.address_line2, b.city, b.state, b.pincode] if x)
    return f"https://www.google.com/maps/search/?api=1&query={quote(q)}"


def address_text(b):
    return ", ".join(x for x in [b.address_line1, b.address_line2, b.landmark, b.city, b.state, b.pincode] if x)


def owner_summary(b):
    return (
        f"New booking {b.order_id}\n{b.puja_name} ({b.package_name})\n{fmt_ist(b.start_at)} IST\n"
        f"Pandit: {b.pandit.name if b.pandit else 'not assigned'}\n"
        f"Customer: {b.customer_name}, {b.customer_phone}\nAddress: {address_text(b)}\nMap: {maps_url(b)}\n"
        f"Total {_money(b.total)}, advance {_money(b.advance_amount)}" + (f"\nFestival: {b.festival}" if b.festival else "")
        + (f"\nNotes: {b.notes}" if b.notes else ""))


def wa_me_link(b):
    """Click-to-chat fallback the frontend can open: customer sends the booking to the pandit."""
    return f"https://wa.me/{settings.PANDIT['WHATSAPP']}?text={quote(owner_summary(b))}"


def _send(b, to, event, role, text, params, suffix=""):
    template = settings.WHATSAPP.get("TEMPLATES", {}).get(event)
    payload = {"to": to, "text": text, "event": event}
    if template:
        payload["template"] = {**template, "params": params}
    outbox.enqueue("whatsapp", payload, dedupe_key=f"{b.order_id}:{event}:{role}{suffix}")


def _owner(b, event, text, suffix=""):
    _send(b, "+" + settings.PANDIT["WHATSAPP"], event, "owner", text, [b.order_id, b.puja_name, fmt_ist(b.start_at)], suffix)


def _customer(b, event, text, suffix=""):
    _send(b, b.customer_phone, event, "customer", text, [b.customer_name, b.order_id, b.puja_name, fmt_ist(b.start_at)],
          suffix)


def _how_to_pay():
    if gateway.enabled():
        return "online on our website"
    return f"by UPI to {settings.PANDIT['UPI_ID']}, submit the UTR number on the website,"


def _pandit(b, pandit, event, text, suffix=""):
    if pandit:
        _send(b, pandit.phone, event, "pandit", text, [b.order_id, b.puja_name, fmt_ist(b.start_at)], f":{pandit.pk}{suffix}")


def _job(b):
    return (f"{b.puja_name} ({b.package_name})\n{fmt_ist(b.start_at)} IST\nCustomer: {b.customer_name} {b.customer_phone}\n"
            f"Venue: {address_text(b)}\nMap: {maps_url(b)}" + (f"\nNotes: {b.notes}" if b.notes else ""))


def booking_created(b):
    _owner(b, "booking_created", owner_summary(b) + "\nStatus: awaiting advance payment")
    _customer(b, "booking_created", (
        f"Namaste {b.customer_name}, your booking {b.order_id} for {b.puja_name} on {fmt_ist(b.start_at)} IST is reserved.\n"
        f"Please pay the advance of {_money(b.advance_amount)} {_how_to_pay()} within "
        f"{settings.BOOKING['HOLD_MINUTES']} minutes to confirm.\nTotal: {_money(b.total)}"))


def payment_submitted(b, payment):
    _owner(b, f"payment_submitted_{payment.id}", (
        f"Payment submitted for {b.order_id}: {_money(payment.amount)} ({payment.kind}), UTR {payment.utr}.\n"
        f"Customer {b.customer_name} {b.customer_phone}. Please verify in your bank app, then confirm."))


def booking_confirmed(b):
    text = (f"Booking {b.order_id} is CONFIRMED.\n{b.puja_name} ({b.package_name})\n{fmt_ist(b.start_at)} IST\n"
            f"Venue: {address_text(b)}\nBalance to pay: {_money(b.total - b.paid_amount)}"
            + (f"\nPandit Ji: {b.pandit.name}, +{digits(b.pandit.phone)}" if b.pandit else ""))
    _customer(b, "booking_confirmed", f"Namaste {b.customer_name}, " + text + f"\nContact: {settings.PANDIT['PHONE']}")
    _owner(b, "booking_confirmed", text + f"\nCustomer: {b.customer_name} {b.customer_phone}\nMap: {maps_url(b)}")
    _pandit(b, b.pandit, "job_confirmed", f"Namaste {b.pandit.name if b.pandit else ''}, you have a booking {b.order_id}.\n{_job(b)}")


def payment_rejected(b, payment):
    _customer(b, f"payment_rejected_{payment.id}", (
        f"Namaste {b.customer_name}, we could not verify the payment with UTR {payment.utr} for {b.order_id}. "
        "Please check the UTR and submit it again."))


def balance_received(b):
    _customer(b, "balance_received", f"Namaste {b.customer_name}, the balance payment for {b.order_id} is received. Thank you.")


def booking_cancelled(b):
    text = f"Booking {b.order_id} ({b.puja_name}, {fmt_ist(b.start_at)} IST) has been cancelled."
    if b.refund_due:
        if b.payments.filter(refund_status="manual").exists():
            text += " Your payment is eligible for refund; we will contact you."
        else:
            text += " Your payment is being refunded to the way you paid, usually within 5 to 7 working days."
    _customer(b, "booking_cancelled", f"Namaste {b.customer_name}, " + text)
    _owner(b, "booking_cancelled", text)
    if b.payments.filter(status="verified").exists():  # the Pandit only heard about paid bookings
        _pandit(b, b.pandit, "job_cancelled", f"Booking {b.order_id} ({b.puja_name}, {fmt_ist(b.start_at)} IST) is cancelled.")


def booking_expired(b):
    _customer(b, "booking_expired", (
        f"Namaste {b.customer_name}, your booking {b.order_id} expired because the advance was not received in time. "
        "You can book again anytime."))


def rescheduled(b, old_start):
    again = f":{uuid.uuid4().hex[:8]}"
    moved = f"moved from {fmt_ist(old_start)} to {fmt_ist(b.start_at)} IST"
    _customer(b, "rescheduled", f"Namaste {b.customer_name}, your puja {b.order_id} is {moved}.", again)
    _pandit(b, b.pandit, "rescheduled", f"Booking {b.order_id} is {moved}.\n{_job(b)}", again)
    _owner(b, "rescheduled", f"{b.order_id} was {moved}.", again)


def leave_clash(pandit, orders):
    text = f"{pandit.name} marked leave but still has bookings: {', '.join(orders)}. Please reassign or call."
    outbox.enqueue("whatsapp", {"to": "+" + settings.PANDIT["WHATSAPP"], "text": text, "event": "leave_clash"},
                   dedupe_key=f"leave:{pandit.pk}:{uuid.uuid4().hex[:8]}")


def reminder(b):
    again = f":{b.reschedule_count}:{int(b.start_at.timestamp())}"  # a moved booking is reminded again
    _customer(b, "reminder", (
        f"Namaste {b.customer_name}, reminder: {b.puja_name} is scheduled for {fmt_ist(b.start_at)} IST at "
        f"{address_text(b)}. Contact: {settings.PANDIT['PHONE']}"), again)


def pandit_changed(b, previous):
    again = f":{uuid.uuid4().hex[:8]}"  # a booking can move back and forth; each move must be sent
    _pandit(b, previous, "job_removed", f"Booking {b.order_id} on {fmt_ist(b.start_at)} IST is no longer assigned to you.", again)
    _pandit(b, b.pandit, "job_confirmed", f"Namaste {b.pandit.name}, you have a booking {b.order_id}.\n{_job(b)}", again)
    _customer(b, "pandit_changed", (
        f"Namaste {b.customer_name}, {b.pandit.name} (+{digits(b.pandit.phone)}) will now perform your puja {b.order_id}."),
        again)


def paid_but_slot_gone(b, payment):
    text = (f"Payment of {_money(payment.amount)} for {b.order_id} arrived after the slot was released and the time is "
            "no longer free. It is being refunded in full.")
    _customer(b, "late_payment", f"Namaste {b.customer_name}, {text} Please book another time.", f":{payment.pk}")
    _owner(b, "late_payment", text, f":{payment.pk}")


def check_manual_payment(b, payment):
    _owner(b, "check_manual_payment", (
        f"ACTION NEEDED: {b.order_id} was paid online, but UTR {payment.utr} for {_money(payment.amount)} was also "
        "submitted. Check your bank and return that money if it arrived."), f":{payment.pk}")


def refund_failed(b, payment):
    _owner(b, "refund_failed", (
        f"ACTION NEEDED: refund of {_money(payment.amount)} for {b.order_id} (payment {payment.utr}) failed. "
        "Check the Razorpay dashboard and retry from the dashboard."), f":{payment.utr}:{payment.refund_attempt}")
