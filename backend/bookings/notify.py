"""WhatsApp notification texts. Each message is queued in the outbox inside the booking transaction."""
from urllib.parse import quote

from django.conf import settings

from core import outbox
from core.timeutil import fmt_ist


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
        f"Customer: {b.customer_name}, {b.customer_phone}\nAddress: {address_text(b)}\nMap: {maps_url(b)}\n"
        f"Total {_money(b.total)}, advance {_money(b.advance_amount)}" + (f"\nFestival: {b.festival}" if b.festival else "")
        + (f"\nNotes: {b.notes}" if b.notes else ""))


def wa_me_link(b):
    """Click-to-chat fallback the frontend can open: customer sends the booking to the pandit."""
    return f"https://wa.me/{settings.PANDIT['WHATSAPP']}?text={quote(owner_summary(b))}"


def _send(b, to, event, role, text, params):
    template = settings.WHATSAPP.get("TEMPLATES", {}).get(event)
    payload = {"to": to, "text": text, "event": event}
    if template:
        payload["template"] = {**template, "params": params}
    outbox.enqueue("whatsapp", payload, dedupe_key=f"{b.order_id}:{event}:{role}")


def _owner(b, event, text):
    _send(b, "+" + settings.PANDIT["WHATSAPP"], event, "owner", text, [b.order_id, b.puja_name, fmt_ist(b.start_at)])


def _customer(b, event, text):
    _send(b, b.customer_phone, event, "customer", text, [b.customer_name, b.order_id, b.puja_name, fmt_ist(b.start_at)])


def booking_created(b):
    _owner(b, "booking_created", owner_summary(b) + "\nStatus: awaiting advance payment")
    _customer(b, "booking_created", (
        f"Namaste {b.customer_name}, your booking {b.order_id} for {b.puja_name} on {fmt_ist(b.start_at)} IST is reserved.\n"
        f"Please pay the advance of {_money(b.advance_amount)} by UPI to {settings.PANDIT['UPI_ID']} within "
        f"{settings.BOOKING['HOLD_MINUTES']} minutes and submit the UTR number to confirm.\nTotal: {_money(b.total)}"))


def payment_submitted(b, payment):
    _owner(b, f"payment_submitted_{payment.id}", (
        f"Payment submitted for {b.order_id}: {_money(payment.amount)} ({payment.kind}), UTR {payment.utr}.\n"
        f"Customer {b.customer_name} {b.customer_phone}. Please verify in your bank app, then confirm."))


def booking_confirmed(b):
    text = (f"Booking {b.order_id} is CONFIRMED.\n{b.puja_name} ({b.package_name})\n{fmt_ist(b.start_at)} IST\n"
            f"Venue: {address_text(b)}\nBalance to pay: {_money(b.total - b.paid_amount)}")
    _customer(b, "booking_confirmed", f"Namaste {b.customer_name}, " + text + f"\nContact: {settings.PANDIT['PHONE']}")
    _owner(b, "booking_confirmed", text + f"\nCustomer: {b.customer_name} {b.customer_phone}\nMap: {maps_url(b)}")


def payment_rejected(b, payment):
    _customer(b, f"payment_rejected_{payment.id}", (
        f"Namaste {b.customer_name}, we could not verify the payment with UTR {payment.utr} for {b.order_id}. "
        "Please check the UTR and submit it again."))


def balance_received(b):
    _customer(b, "balance_received", f"Namaste {b.customer_name}, the balance payment for {b.order_id} is received. Thank you.")


def booking_cancelled(b):
    text = f"Booking {b.order_id} ({b.puja_name}, {fmt_ist(b.start_at)} IST) has been cancelled."
    if b.refund_due:
        text += " Your advance is eligible for refund; we will contact you."
    _customer(b, "booking_cancelled", f"Namaste {b.customer_name}, " + text)
    _owner(b, "booking_cancelled", text)


def booking_expired(b):
    _customer(b, "booking_expired", (
        f"Namaste {b.customer_name}, your booking {b.order_id} expired because the advance was not received in time. "
        "You can book again anytime."))


def reminder(b):
    _customer(b, "reminder", (
        f"Namaste {b.customer_name}, reminder: {b.puja_name} is scheduled for {fmt_ist(b.start_at)} IST at "
        f"{address_text(b)}. Contact: {settings.PANDIT['PHONE']}"))
