"""Booking business logic. Everything that changes money or slot state runs inside a DB transaction."""
import math
import re
import uuid
from datetime import UTC, datetime, timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Count, Q

from catalog import store
from core import outbox
from core.errors import bad_request, conflict, not_found
from core.ids import new_order_id, new_token, sha256
from core.timeutil import UNIT_MIN, days_in_month, from_minutes, ist_to_utc, to_minutes, today_ist, unit_key
from pandits.models import Leave, Pandit
from pandits.views import eligible

from . import notify
from .models import Booking, Payment, Review, SlotLock

B = lambda: settings.BOOKING  # noqa: E731 - read lazily so tests can override settings
UTR_RE = re.compile(r"^[A-Za-z0-9]{8,30}$")
ACTIVE = (Booking.Status.PENDING_PAYMENT, Booking.Status.PAYMENT_SUBMITTED, Booking.Status.CONFIRMED)


# ---------------------------------------------------------------- history / index
def record(booking, event, actor=None, data=None):
    """Append to the booking history (stored in MongoDB by the outbox) and refresh the search index."""
    outbox.enqueue("history", {
        "event_id": str(uuid.uuid4()), "order_id": booking.order_id, "event": event, "actor": actor,
        "data": data or {}, "at": datetime.now(UTC).isoformat()})
    outbox.enqueue("index_booking", {"order_id": booking.order_id})


def _actor(user):
    return f"admin:{user.pk}" if user and user.is_staff else (f"user:{user.pk}" if user else "guest")


# ---------------------------------------------------------------- slots
def _units(d, start_min, duration):
    count = math.ceil((duration + B()["BUFFER_MINUTES"]) / UNIT_MIN)
    return [unit_key(d, m) for m in (start_min + i * UNIT_MIN for i in range(count)) if m < 24 * 60]


def _work_range():
    return to_minutes(B()["WORK_START"]), to_minutes(B()["WORK_END"])


def _taken(d_from, d_to, now, ignore_booking=None):
    """{pandit_id: {units}} for live locks. Key None holds blocks that apply to every Pandit."""
    qs = SlotLock.objects.filter(unit__gte=f"{d_from.isoformat()}T0000", unit__lte=f"{d_to.isoformat()}T2359")
    qs = qs.filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
    if ignore_booking:
        qs = qs.exclude(booking_id=ignore_booking)
    taken = {}
    for pandit_id, unit in qs.values_list("pandit_id", "unit"):
        taken.setdefault(pandit_id, set()).add(unit)
    for pandit_id, day in Leave.objects.filter(date__range=(d_from, d_to)).values_list("pandit_id", "date"):
        taken.setdefault(pandit_id, set()).update(unit_key(day, m) for m in range(0, 24 * 60, UNIT_MIN))
    return taken


def _is_free(pandit_id, units, taken):
    return not any(u in taken.get(None, ()) or u in taken.get(pandit_id, ()) for u in units)


def candidates(puja_slug, pandit_id=None):
    """Ids of Pandits who can perform this puja, or just the requested one."""
    qs = eligible(puja_slug)
    if pandit_id is not None:
        qs = qs.filter(pk=pandit_id)
        if not qs.exists():
            raise bad_request("invalid_pandit", "That Pandit Ji does not perform this puja")
    return list(qs.values_list("id", flat=True))


def _slot_state(d, start_min, duration, pandit_ids, taken, now):
    """pandit_ids=None checks only the time rules, not availability."""
    ws, we = _work_range()
    if start_min < ws or start_min + duration > we:
        return False, "outside_hours"
    if ist_to_utc(d, from_minutes(start_min)) < now + timedelta(hours=B()["MIN_LEAD_HOURS"]):
        return False, "too_soon"
    if d > today_ist(now) + timedelta(days=B()["MAX_ADVANCE_DAYS"]):
        return False, "too_far"
    if pandit_ids is not None:
        units = _units(d, start_min, duration)
        if not any(_is_free(i, units, taken) for i in pandit_ids):
            return False, "booked"
    return True, None


def slots_for_date(puja, d, now=None, pandit_id=None, ignore_booking=None):
    now = now or datetime.now(UTC)
    expire_stale(now)
    ws, we = _work_range()
    ids = candidates(puja["slug"], pandit_id)
    taken = _taken(d, d, now, ignore_booking)
    out = []
    for m in range(ws, we, UNIT_MIN):
        if m + puja["duration_min"] > we:
            break
        ok, reason = _slot_state(d, m, puja["duration_min"], ids, taken, now)
        out.append({"time": from_minutes(m), "end_time": from_minutes(m + puja["duration_min"]),
                    "available": ok, **({"reason": reason} if reason else {})})
    return out


def calendar_for_month(puja, year, month, now=None, pandit_id=None):
    now = now or datetime.now(UTC)
    expire_stale(now)
    days = days_in_month(year, month)
    ids = candidates(puja["slug"], pandit_id)
    taken = _taken(days[0], days[-1], now)
    ws, we = _work_range()
    res = []
    for d in days:
        n = sum(1 for m in range(ws, we, UNIT_MIN) if m + puja["duration_min"] <= we
                and _slot_state(d, m, puja["duration_min"], ids, taken, now)[0])
        res.append({"date": d.isoformat(), "available_slots": n})
    return res


def resolve_slot(puja, d, hhmm, now=None):
    now = now or datetime.now(UTC)
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", hhmm or ""):
        raise bad_request("invalid_time", "time must be HH:MM")
    m = to_minutes(hhmm)
    if m % UNIT_MIN:
        raise bad_request("invalid_time", f"time must be on a {UNIT_MIN}-minute boundary")
    ok, reason = _slot_state(d, m, puja["duration_min"], None, {}, now)  # 'booked' is decided by the DB constraint
    if not ok:
        msgs = {"outside_hours": "That time is outside working hours or the puja would run past closing time.",
                "too_soon": f"Bookings need at least {B()['MIN_LEAD_HOURS']} hours notice.",
                "too_far": f"Bookings open up to {B()['MAX_ADVANCE_DAYS']} days ahead."}
        raise bad_request(reason, msgs[reason])
    start = ist_to_utc(d, hhmm)
    return start, start + timedelta(minutes=puja["duration_min"]), _units(d, m, puja["duration_min"])


# ---------------------------------------------------------------- pricing
def compute_quote(puja, package_key, add_on_keys, festival, festivals):
    pkg = next((p for p in puja["packages"] if p["key"] == package_key), None) if package_key else puja["packages"][0]
    if pkg is None:
        raise bad_request("invalid_package", "Unknown package for this puja")
    seen, chosen = set(), []
    for key in add_on_keys or []:
        if key in seen:
            continue
        seen.add(key)
        a = next((x for x in puja.get("add_ons", []) if x["key"] == key), None)
        if a is None:
            raise bad_request("invalid_add_on", f"Unknown add-on '{key}'")
        if pkg["includes_materials"] and a.get("included_in_full"):
            raise bad_request("add_on_included", f"'{a['name']}' is already included in the {pkg['name']}")
        chosen.append({"key": a["key"], "name": a["name"], "price": a["price"]})
    if festival and festival not in festivals:
        raise bad_request("invalid_festival", "Unknown festival")
    subtotal = pkg["price"] + sum(a["price"] for a in chosen)
    pct = B()["FESTIVAL_ADVANCE_PERCENT"] if festival else B()["ADVANCE_PERCENT"]
    advance = min(subtotal, math.ceil(subtotal * pct / 100))
    return {"package": {"key": pkg["key"], "name": pkg["name"], "price": pkg["price"],
                        "includes_materials": pkg["includes_materials"]},
            "add_ons": chosen, "festival": festival or "", "subtotal": subtotal, "total": subtotal,
            "advance_percent": pct, "advance_amount": advance, "balance_amount": subtotal - advance}


# ---------------------------------------------------------------- lifecycle
def _expire_one(pk, now):
    with transaction.atomic():
        b = Booking.objects.select_for_update().get(pk=pk)
        if b.status != Booking.Status.PENDING_PAYMENT or not b.hold_expires_at or b.hold_expires_at >= now:
            return
        b.status = Booking.Status.EXPIRED
        b.save(update_fields=["status", "updated_at"])
        SlotLock.objects.filter(booking=b).delete()
        record(b, "expired", "system")
        notify.booking_expired(b)


def expire_stale(now=None):
    now = now or datetime.now(UTC)
    ids = list(Booking.objects.filter(status=Booking.Status.PENDING_PAYMENT, hold_expires_at__lt=now)
               .values_list("id", flat=True)[:100])
    for pk in ids:
        _expire_one(pk, now)
    return len(ids)


def lock_units(b, pandit_id, units, expires_at):
    """Claim a Pandit's time. False if any unit is already taken; nothing is claimed in that case."""
    if Leave.objects.filter(pandit_id=pandit_id, date__in={u[:10] for u in units}).exists():
        return False
    try:
        with transaction.atomic():  # savepoint: a clash must not poison the outer transaction
            SlotLock.objects.bulk_create(
                [SlotLock(unit=u, booking=b, pandit_id=pandit_id, expires_at=expires_at) for u in units])
    except IntegrityError:
        return False
    return True


def _booking_units(b):
    return _units(b.date, to_minutes(b.time), b.duration_min)


def reacquire_slot(b):
    """For a payment that arrives after the hold expired: take the same Pandit and time again if still free."""
    now = datetime.now(UTC)
    units = _booking_units(b)
    if b.start_at <= now or not b.pandit_id or not b.pandit.active:
        return False
    if _taken(b.date, b.date, now).get(None, set()) & set(units):
        return False
    lapsed = SlotLock.objects.filter(pandit_id=b.pandit_id, unit__in=units, expires_at__lt=now)
    for pk in sorted(set(lapsed.values_list("booking_id", flat=True)) - {b.pk, None}):
        _expire_one(pk, now)
    return lock_units(b, b.pandit_id, units, None)


def assign_pandit(booking, pandit_id, admin):
    """Admin moves a booking to another Pandit."""
    with transaction.atomic():
        b = _locked(booking.pk)
        if b.status not in ACTIVE:
            raise conflict("not_assignable", f"A {b.status} booking cannot be reassigned")
        if pandit_id == b.pandit_id:
            return b
        candidates(b.puja_slug, pandit_id)
        units = _booking_units(b)
        SlotLock.objects.filter(booking=b).delete()
        if _taken(b.date, b.date, datetime.now(UTC)).get(None, set()) & set(units) \
                or not lock_units(b, pandit_id, units, b.hold_expires_at):
            raise conflict("pandit_busy", "That Pandit Ji is not free at this time")
        previous = b.pandit
        b.pandit = Pandit.objects.get(pk=pandit_id)
        b.save(update_fields=["pandit", "updated_at"])
        record(b, "reassigned", _actor(admin), {"pandit": pandit_id})
        if b.status == Booking.Status.CONFIRMED:
            notify.pandit_changed(b, previous)
    return b


def create_booking(d, user=None, now=None):
    now = now or datetime.now(UTC)
    expire_stale(now)
    puja = store.get_puja(d["puja"])
    if not puja:
        raise not_found("Puja not found")
    q = compute_quote(puja, d.get("package"), d.get("add_ons"), d.get("festival"), store.list_festivals())
    start, end, units = resolve_slot(puja, d["date"], d["time"], now)
    hold = now + timedelta(minutes=B()["HOLD_MINUTES"])
    ids = candidates(puja["slug"], d.get("pandit"))
    if not ids:
        raise conflict("no_pandit", "No Pandit Ji is available for this puja yet. Please send an enquiry.")
    # least busy Pandit that day first
    busy = dict(Booking.objects.filter(date=d["date"], status__in=ACTIVE, pandit_id__in=ids)
                .values_list("pandit_id").annotate(n=Count("id")))
    ids.sort(key=lambda i: busy.get(i, 0))
    raw_token = new_token()
    c, a = d["customer"], d["address"]
    order_id = new_order_id()
    while Booking.objects.filter(order_id=order_id).exists():
        order_id = new_order_id()
    with transaction.atomic():
        b = Booking.objects.create(
            order_id=order_id, user=user if user and user.is_authenticated else None, access_token_hash=sha256(raw_token),
            customer_name=c["name"], customer_phone=c["phone"], customer_email=c.get("email") or "",
            puja_slug=puja["slug"], puja_name=puja["name"], package_key=q["package"]["key"],
            package_name=q["package"]["name"], package_price=q["package"]["price"],
            includes_materials=q["package"]["includes_materials"], add_ons=q["add_ons"], festival=q["festival"],
            notes=d.get("notes") or "", address_line1=a["line1"], address_line2=a.get("line2") or "", city=a["city"],
            state=a["state"], pincode=a["pincode"], landmark=a.get("landmark") or "", latitude=a.get("lat"),
            longitude=a.get("lng"), date=d["date"], time=d["time"], start_at=start, end_at=end,
            duration_min=puja["duration_min"], subtotal=q["subtotal"], total=q["total"],
            advance_percent=q["advance_percent"], advance_amount=q["advance_amount"],
            balance_amount=q["balance_amount"], hold_expires_at=hold)
        everyone = _taken(d["date"], d["date"], now).get(None, set())
        pandit_id = None if everyone & set(units) else next((i for i in ids if lock_units(b, i, units, hold)), None)
        if pandit_id is None:
            raise conflict("slot_taken", "That time was just booked by someone else. Please pick another slot.")
        b.pandit = Pandit.objects.get(pk=pandit_id)
        b.save(update_fields=["pandit"])
        record(b, "created", _actor(user), {"total": b.total, "advance": b.advance_amount, "start": start.isoformat()})
        notify.booking_created(b)
    return b, raw_token


def _locked(booking_id):
    return Booking.objects.select_for_update().get(pk=booking_id)


def submit_payment(booking, kind, utr, user=None, now=None):
    now = now or datetime.now(UTC)
    utr = (utr or "").strip().upper()
    if not UTR_RE.fullmatch(utr):
        raise bad_request("invalid_utr", "UTR must be 8-30 letters or digits")
    with transaction.atomic():
        b = _locked(booking.pk)
        if kind == Payment.Kind.ADVANCE:
            if b.status == Booking.Status.EXPIRED:
                raise conflict("booking_expired", "This booking expired. Please book again.")
            if b.status != Booking.Status.PENDING_PAYMENT:
                raise conflict("not_awaiting_advance", f"Advance cannot be submitted while booking is {b.status}")
            amount = b.advance_amount
        else:
            if b.status != Booking.Status.CONFIRMED or b.total - b.paid_amount <= 0:
                raise conflict("no_balance_due", "There is no balance due on this booking")
            if b.payments.filter(kind=kind, status=Payment.Status.SUBMITTED).exists():
                raise conflict("payment_pending", "A balance payment is already waiting for verification")
            amount = b.total - b.paid_amount
        try:
            with transaction.atomic():
                p = Payment.objects.create(booking=b, kind=kind, amount=amount, utr=utr)
        except IntegrityError:
            raise conflict("utr_used", "This UTR has already been submitted") from None
        if kind == Payment.Kind.ADVANCE:
            b.status, b.hold_expires_at = Booking.Status.PAYMENT_SUBMITTED, None
            b.save(update_fields=["status", "hold_expires_at", "updated_at"])
            SlotLock.objects.filter(booking=b).update(expires_at=None)
        record(b, "payment_submitted", _actor(user), {"payment": p.pk, "kind": kind, "amount": amount, "utr": utr})
        notify.payment_submitted(b, p)
    return p


def verify_payment(payment_id, admin):
    with transaction.atomic():
        p = Payment.objects.select_for_update().select_related("booking").get(pk=payment_id)
        b = _locked(p.booking_id)
        if p.status != Payment.Status.SUBMITTED:
            raise conflict("payment_not_pending", f"Payment is already {p.status}")
        wanted = Booking.Status.PAYMENT_SUBMITTED if p.kind == Payment.Kind.ADVANCE else Booking.Status.CONFIRMED
        if b.status != wanted:
            raise conflict("booking_not_payable", f"Booking is {b.status}; reject this payment instead")
        p.status, p.verified_at, p.verified_by = Payment.Status.VERIFIED, datetime.now(UTC), admin
        p.save(update_fields=["status", "verified_at", "verified_by"])
        b.paid_amount += p.amount
        fields = ["paid_amount", "updated_at"]
        if p.kind == Payment.Kind.ADVANCE:
            b.status = Booking.Status.CONFIRMED
            fields.append("status")
        b.save(update_fields=fields)
        record(b, "payment_verified", _actor(admin), {"payment": p.pk, "amount": p.amount, "kind": p.kind})
        if p.kind == Payment.Kind.ADVANCE:
            record(b, "confirmed", _actor(admin))
            notify.booking_confirmed(b)
        else:
            notify.balance_received(b)
    return p


def reject_payment(payment_id, admin, note=""):
    with transaction.atomic():
        p = Payment.objects.select_for_update().select_related("booking").get(pk=payment_id)
        b = _locked(p.booking_id)
        if p.status != Payment.Status.SUBMITTED:
            raise conflict("payment_not_pending", f"Payment is already {p.status}")
        p.status, p.note = Payment.Status.REJECTED, note[:200]
        p.save(update_fields=["status", "note"])
        if p.kind == Payment.Kind.ADVANCE and b.status == Booking.Status.PAYMENT_SUBMITTED:
            hold = datetime.now(UTC) + timedelta(minutes=B()["HOLD_MINUTES"])
            b.status, b.hold_expires_at = Booking.Status.PENDING_PAYMENT, hold
            b.save(update_fields=["status", "hold_expires_at", "updated_at"])
            SlotLock.objects.filter(booking=b).update(expires_at=hold)
        record(b, "payment_rejected", _actor(admin), {"payment": p.pk, "note": note})
        notify.payment_rejected(b, p)
    return p


def cancel_booking(booking, actor_user, reason="", now=None, refund=True):
    now = now or datetime.now(UTC)
    with transaction.atomic():
        b = _locked(booking.pk)
        if b.status not in ACTIVE:
            raise conflict("not_cancellable", f"A {b.status} booking cannot be cancelled")
        late = b.start_at - now < timedelta(hours=B()["CANCEL_CUTOFF_HOURS"])
        is_admin = bool(actor_user and actor_user.is_staff)
        if late and b.status == Booking.Status.CONFIRMED and not is_admin:
            raise conflict("too_late_to_cancel", f"Confirmed bookings can be cancelled online up to "
                           f"{B()['CANCEL_CUTOFF_HOURS']} hours before the puja. Please call {settings.PANDIT['PHONE']}.")
        b.status, b.cancelled_at, b.cancel_reason = Booking.Status.CANCELLED, now, reason[:200]
        # when the business cancels, the customer gets the money back even at short notice
        verified = list(b.payments.filter(status=Payment.Status.VERIFIED))
        b.refund_due = bool(verified) and (refund if is_admin else not late)
        b.hold_expires_at = None
        b.save(update_fields=["status", "cancelled_at", "cancel_reason", "refund_due", "hold_expires_at", "updated_at"])
        SlotLock.objects.filter(booking=b).delete()
        # a UTR still awaiting verification may be real money: keep it on the owner's to-do list
        b.payments.filter(status=Payment.Status.SUBMITTED).update(
            status=Payment.Status.REJECTED, refund_status=Payment.Refund.MANUAL,
            note="booking cancelled: check the bank and return the money if it arrived")
        if b.refund_due:
            from .payments import request_refund  # local import: payments builds on this module
            for p in verified:
                request_refund(p, "booking cancelled")
        record(b, "cancelled", _actor(actor_user), {"reason": reason, "refund_due": b.refund_due})
        notify.booking_cancelled(b)
    return b


def complete_booking(booking, admin):
    with transaction.atomic():
        b = _locked(booking.pk)
        if b.status != Booking.Status.CONFIRMED:
            raise conflict("not_confirmed", "Only confirmed bookings can be completed")
        b.status = Booking.Status.COMPLETED
        b.pandit_share = b.total * b.pandit.share_percent // 100 if b.pandit else 0
        b.save(update_fields=["status", "pandit_share", "updated_at"])
        record(b, "completed", _actor(admin))
    return b


def block_time(date_from, date_to, start_min, end_min, reason, admin, pandit_id=None):
    """Admin blocks (leave, festivals, travel) for one Pandit, or everyone. Returns (blocked, already_taken)."""
    blocked, taken = [], []
    # units that already have a booking: reported so the owner can reassign or cancel those
    qs = SlotLock.objects.filter(booking__isnull=False).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=datetime.now(UTC)))
    if pandit_id is not None:
        qs = qs.filter(pandit_id=pandit_id)
    booked = set(qs.values_list("unit", flat=True))
    d = date_from
    while d <= date_to:
        for m in range(start_min, end_min, UNIT_MIN):
            u = unit_key(d, m)
            if u in booked:
                taken.append(u)
                if pandit_id is not None:
                    continue  # a block for everyone is still created: it stops other Pandits being booked
            try:
                with transaction.atomic():
                    SlotLock.objects.create(unit=u, pandit_id=pandit_id, reason=reason[:120] or "blocked")
                blocked.append(u)
            except IntegrityError:
                if u not in taken:
                    taken.append(u)
        d += timedelta(days=1)
    return blocked, taken


def reschedule_blocker(b, is_admin=False, now=None):
    """Why this booking cannot be moved online, or None if it can."""
    now = now or datetime.now(UTC)
    if b.status not in ACTIVE:
        return "not_reschedulable", f"A {b.status} booking cannot be moved"
    if b.status == Booking.Status.PENDING_PAYMENT and b.hold_expires_at and b.hold_expires_at <= now:
        return "booking_expired", "This booking expired. Please book again."
    if is_admin:
        return None
    call = f"Please call {settings.PANDIT['PHONE']}."
    if b.festival:
        return "festival_booking", f"Festival bookings cannot be moved online. {call}"
    if b.reschedule_count >= B()["MAX_RESCHEDULES"]:
        return "too_many_changes", f"This booking has already been moved. {call}"
    if b.start_at - now < timedelta(hours=B()["CANCEL_CUTOFF_HOURS"]):
        return "too_late_to_reschedule", (f"Bookings can be moved online up to {B()['CANCEL_CUTOFF_HOURS']} hours "
                                          f"before the puja. {call}")
    return None


def reschedule_booking(booking, d, hhmm, actor_user, now=None):
    """Same puja, price and Pandit at a new time. If the new time is taken, nothing changes."""
    now = now or datetime.now(UTC)
    is_admin = bool(actor_user and actor_user.is_staff)
    expire_stale(now)
    with transaction.atomic():
        b = _locked(booking.pk)
        blocker = reschedule_blocker(b, is_admin, now)
        if blocker:
            raise conflict(*blocker)
        if b.date == d and b.time == hhmm:
            return b
        start, end, units = resolve_slot({"duration_min": b.duration_min}, d, hhmm, now)
        busy = conflict("slot_taken", "Your Pandit Ji is not free at that time. Please pick another slot.")
        if not b.pandit or not b.pandit.active or _taken(d, d, now).get(None, set()) & set(units):
            raise busy
        SlotLock.objects.filter(booking=b).delete()
        expires = b.hold_expires_at if b.status == Booking.Status.PENDING_PAYMENT else None
        if not lock_units(b, b.pandit_id, units, expires):
            raise busy  # rolls the delete back
        old = b.start_at
        b.date, b.time, b.start_at, b.end_at, b.reminder_sent_at = d, hhmm, start, end, None
        if not is_admin:
            b.reschedule_count += 1
        b.save(update_fields=["date", "time", "start_at", "end_at", "reminder_sent_at", "reschedule_count", "updated_at"])
        record(b, "rescheduled", _actor(actor_user), {"from": old.isoformat(), "to": start.isoformat()})
        notify.rescheduled(b, old)
    return b


def add_review(booking, rating, comment):
    with transaction.atomic():
        b = _locked(booking.pk)
        if b.status != Booking.Status.COMPLETED:
            raise conflict("not_completed", "You can rate the puja after it is completed")
        if Review.objects.filter(booking=b).exists():
            raise conflict("already_reviewed", "You have already rated this puja")
        Review.objects.create(booking=b, rating=rating, comment=comment)
        record(b, "reviewed", "customer", {"rating": rating})
    return b


def unblock_time(date_from, date_to, pandit_id=None):
    qs = SlotLock.objects.filter(booking__isnull=True, pandit_id=pandit_id,
                                 unit__gte=f"{date_from.isoformat()}T0000",
                                 unit__lte=f"{date_to.isoformat()}T2359")
    n, _ = qs.delete()
    return n


def queue_reminders(now=None):
    now = now or datetime.now(UTC)
    ids = list(Booking.objects.filter(status=Booking.Status.CONFIRMED, reminder_sent_at__isnull=True,
                                      start_at__gt=now, start_at__lte=now + timedelta(hours=24)).values_list("id", flat=True))
    for pk in ids:
        with transaction.atomic():
            b = _locked(pk)
            if b.reminder_sent_at is None and b.status == Booking.Status.CONFIRMED:
                b.reminder_sent_at = now
                b.save(update_fields=["reminder_sent_at"])
                notify.reminder(b)
    return len(ids)



