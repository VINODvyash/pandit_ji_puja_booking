import io
import json
from datetime import UTC, datetime

import qrcode
import qrcode.image.svg
from django.conf import settings
from django.db.models import Count, Q, Sum
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from catalog import store
from catalog.serializers import valid_slug
from core import mongo, outbox, search
from core.errors import ApiError, bad_request, not_found
from core.ids import safe_equal, sha256
from core.timeutil import parse_date, to_minutes
from pandits.models import Pandit

from . import captcha, enquiry, gateway, notify, payments, services
from .models import Booking, Payment, Review
from .serializers import (
    AdminCancelSerializer,
    AssignSerializer,
    BlockSerializer,
    BookingCreateSerializer,
    CancelSerializer,
    CashSerializer,
    CheckoutSerializer,
    CheckoutVerifySerializer,
    PaymentSubmitSerializer,
    QuoteSerializer,
    RejectSerializer,
    RescheduleSerializer,
    ReviewSerializer,
    ReviewUpdateSerializer,
)


# ------------------------------------------------------------------ serialisation
def payment_json(p):
    return {"id": p.pk, "kind": p.kind, "amount": p.amount, "utr": p.utr, "status": p.status, "note": p.note,
            "submitted_at": p.submitted_at, "verified_at": p.verified_at, "method": p.method,
            "refund_status": p.refund_status}


def _pandit_json(b, admin):
    if not b.pandit_id:
        return None
    out = {"id": b.pandit_id, "name": b.pandit.name}
    # the customer gets the Pandit's number only once the advance is paid
    if admin or b.status in (Booking.Status.CONFIRMED, Booking.Status.COMPLETED):
        out["phone"] = b.pandit.phone
    return out


def _review_json(r):
    return {"id": r.pk, "rating": r.rating, "comment": r.comment, "hidden": r.hidden} if r else None


def booking_json(b, admin=False):
    out = {
        "order_id": b.order_id, "status": b.status,
        "puja": {"slug": b.puja_slug, "name": b.puja_name},
        "package": {"key": b.package_key, "name": b.package_name, "price": b.package_price,
                    "includes_materials": b.includes_materials},
        "add_ons": b.add_ons, "festival": b.festival, "notes": b.notes,
        "date": b.date.isoformat(), "time": b.time, "start_at": b.start_at, "end_at": b.end_at,
        "duration_min": b.duration_min,
        "pandit": _pandit_json(b, admin),
        "customer": {"name": b.customer_name, "phone": b.customer_phone, "email": b.customer_email},
        "address": {"line1": b.address_line1, "line2": b.address_line2, "landmark": b.landmark, "city": b.city,
                    "state": b.state, "pincode": b.pincode,
                    "lat": float(b.latitude) if b.latitude is not None else None,
                    "lng": float(b.longitude) if b.longitude is not None else None,
                    "map_url": notify.maps_url(b)},
        "pricing": {"subtotal": b.subtotal, "total": b.total, "advance_percent": b.advance_percent,
                    "advance_amount": b.advance_amount, "balance_amount": b.balance_amount,
                    "paid_amount": b.paid_amount, "due_amount": b.total - b.paid_amount},
        "payments": [payment_json(p) for p in b.payments.all()],
        "hold_expires_at": b.hold_expires_at, "refund_due": b.refund_due, "created_at": b.created_at,
        "whatsapp_link": notify.wa_me_link(b),
        "can_reschedule": services.reschedule_blocker(b, admin) is None,
        "review": _review_json(getattr(b, "review", None)),
    }
    if admin:
        out["user_id"] = b.user_id
    return out


def get_booking_for(request, order_id):
    """Admin, the owning user, or a guest holding the booking token. Anyone else gets 404 (no enumeration)."""
    b = Booking.objects.filter(order_id=order_id).first()
    if b:
        user = request.user if getattr(request, "user", None) and request.user.is_authenticated else None
        if user and (user.is_staff or b.user_id == user.pk):
            return b
        token = request.headers.get("X-Booking-Token", "")
        if token and safe_equal(b.access_token_hash, sha256(token)):
            return b
    raise not_found("Booking not found")


# ------------------------------------------------------------------ public info
class MetaView(APIView):
    def get(self, request):
        c, p = settings.BOOKING, settings.PANDIT
        return Response({
            "pandit": {"name": p["NAME"], "phone": p["PHONE"], "whatsapp": p["WHATSAPP"], "address": p["ADDRESS"],
                       "email": p["EMAIL"]},
            "payment": {"online": gateway.enabled(), "manual_upi": settings.PAYMENTS["MANUAL_UPI"],
                        "upi_id": p["UPI_ID"] if settings.PAYMENTS["MANUAL_UPI"] else "",
                        "upi_name": p["UPI_NAME"] if settings.PAYMENTS["MANUAL_UPI"] else ""},
            "rules": {"advance_percent": c["ADVANCE_PERCENT"], "festival_advance_percent": c["FESTIVAL_ADVANCE_PERCENT"],
                      "hold_minutes": c["HOLD_MINUTES"], "min_lead_hours": c["MIN_LEAD_HOURS"],
                      "max_advance_days": c["MAX_ADVANCE_DAYS"], "cancel_cutoff_hours": c["CANCEL_CUTOFF_HOURS"],
                      "working_hours": {"start": c["WORK_START"], "end": c["WORK_END"]}, "timezone": "Asia/Kolkata"},
        })


class CaptchaView(APIView):
    throttle_scope = "captcha"

    def get(self, request):
        cid, _text, svg = captcha.issue()
        return Response({"captcha_id": cid, "svg": svg, "expires_in": 600})


def _pandit_param(request, name="pandit"):
    raw = request.query_params.get(name, "")
    if not raw:
        return None
    if not raw.isdigit() or len(raw) > 9:
        raise bad_request("invalid_pandit", "Unknown Pandit")
    return int(raw)


def _require_manual_upi():
    if not settings.PAYMENTS["MANUAL_UPI"]:
        raise ApiError(409, "manual_payment_disabled", "Please use online payment")


def _require_gateway():
    if not gateway.enabled():
        raise ApiError(409, "online_payment_disabled", "Online payment is not set up")


def _puja_or_404(slug):
    puja = store.get_puja(slug) if valid_slug(slug) else None
    if not puja:
        raise not_found("Puja not found")
    return puja


class SlotsView(APIView):
    def get(self, request, slug):
        puja = _puja_or_404(slug)
        d = parse_date(request.query_params.get("date", ""))
        if not d:
            raise bad_request("invalid_date", "date must be YYYY-MM-DD")
        slots = services.slots_for_date(puja, d, pandit_id=_pandit_param(request))
        return Response({"puja": slug, "date": d.isoformat(), "duration_min": puja["duration_min"],
                         "available_count": sum(s["available"] for s in slots), "slots": slots})


class CalendarView(APIView):
    def get(self, request, slug):
        puja = _puja_or_404(slug)
        m = request.query_params.get("month", "")
        d = parse_date(m + "-01") if len(m) == 7 else None
        if not d:
            raise bad_request("invalid_month", "month must be YYYY-MM")
        return Response({"puja": slug, "month": m, "days": services.calendar_for_month(puja, d.year, d.month,
                                                                          pandit_id=_pandit_param(request))})


class QuoteView(APIView):
    def post(self, request):
        s = QuoteSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        puja = _puja_or_404(d["puja"])
        q = services.compute_quote(puja, d.get("package"), d.get("add_ons"), d.get("festival"), store.list_festivals())
        return Response(q)


# ------------------------------------------------------------------ bookings
class BookingCreateView(APIView):
    throttle_scope = "booking"

    def post(self, request):
        s = BookingCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        user = request.user if request.user and request.user.is_authenticated else None
        if user is None and not captcha.verify(d.get("captcha_id"), d.get("captcha_answer")):
            raise bad_request("captcha_failed", "Captcha is missing, wrong or expired. Please try again.")
        b, token = services.create_booking(d, user)
        body = booking_json(b)
        body["access_token"] = token  # shown once; guests send it back as X-Booking-Token
        return Response(body, status=201)


class BookingDetailView(APIView):
    def get(self, request, order_id):
        return Response(booking_json(get_booking_for(request, order_id)))


class PaymentInfoView(APIView):
    def get(self, request, order_id):
        _require_manual_upi()
        b = get_booking_for(request, order_id)
        if b.status == Booking.Status.CONFIRMED and b.total - b.paid_amount > 0:
            kind, amount = "balance", b.total - b.paid_amount
        elif b.status == Booking.Status.PENDING_PAYMENT:
            kind, amount = "advance", b.advance_amount
        else:
            raise ApiError(409, "nothing_to_pay", f"No payment is due while the booking is {b.status}")
        from urllib.parse import quote, urlencode
        p = settings.PANDIT
        link = "upi://pay?" + urlencode({"pa": p["UPI_ID"], "pn": p["UPI_NAME"], "am": f"{amount:.2f}", "cu": "INR",
                                         "tn": f"{b.order_id} {kind}", "tr": b.order_id}, quote_via=quote)
        buf = io.BytesIO()
        qrcode.make(link, image_factory=qrcode.image.svg.SvgPathImage).save(buf)
        return Response({"order_id": b.order_id, "kind": kind, "amount": amount, "upi_id": p["UPI_ID"],
                         "payee": p["UPI_NAME"], "upi_link": link, "qr_svg": buf.getvalue().decode(),
                         "reference": b.order_id, "hold_expires_at": b.hold_expires_at})


class PaymentSubmitView(APIView):
    throttle_scope = "payment"

    def post(self, request, order_id):
        _require_manual_upi()
        b = get_booking_for(request, order_id)
        s = PaymentSubmitSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        user = request.user if request.user and request.user.is_authenticated else None
        services.submit_payment(b, s.validated_data["kind"], s.validated_data["utr"], user)
        b.refresh_from_db()
        return Response(booking_json(b), status=201)


class CheckoutView(APIView):
    """Open a Razorpay order; the browser passes the result to Razorpay Checkout."""
    throttle_scope = "payment"

    def post(self, request, order_id):
        _require_gateway()
        b = get_booking_for(request, order_id)
        s = CheckoutSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        go, seconds_left = payments.start_checkout(b, s.validated_data["kind"])
        return Response({
            "key_id": settings.PAYMENTS["KEY_ID"], "razorpay_order_id": go.order_ref, "amount": go.amount * 100,
            "currency": "INR", "name": settings.PAYMENTS["BUSINESS_NAME"], "description": f"{b.puja_name} ({go.kind})",
            "prefill": {"name": b.customer_name, "contact": b.customer_phone, "email": b.customer_email},
            "timeout_seconds": seconds_left})


class CheckoutVerifyView(APIView):
    throttle_scope = "payment"

    def post(self, request, order_id):
        _require_gateway()
        b = get_booking_for(request, order_id)
        s = CheckoutVerifySerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        done = payments.confirm_checkout(b, d["razorpay_order_id"], d["razorpay_payment_id"], d["razorpay_signature"])
        b.refresh_from_db()
        return Response(booking_json(b), status=200 if done else 202)


class RazorpayWebhookView(APIView):
    """Server-to-server notifications from Razorpay, trusted only when the signature over the raw body matches."""
    authentication_classes = []
    throttle_classes = []

    def post(self, request):
        raw = request.body
        if not gateway.valid_webhook_signature(raw, request.headers.get("X-Razorpay-Signature", "")):
            raise bad_request("invalid_signature", "Bad signature")
        try:
            event = json.loads(raw)
        except ValueError:
            raise bad_request("invalid_body", "Body is not JSON") from None
        payments.handle_webhook(event)
        return Response({"status": "ok"})


class BookingCancelView(APIView):
    def post(self, request, order_id):
        b = get_booking_for(request, order_id)
        user = request.user if request.user and request.user.is_authenticated else None
        cls = AdminCancelSerializer if user and user.is_staff else CancelSerializer
        s = cls(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        b = services.cancel_booking(b, user, d["reason"], refund=d.get("refund", True))
        return Response(booking_json(b))


class BookingSlotsView(APIView):
    """Free times for moving this booking: its own current time does not count as taken."""

    def get(self, request, order_id):
        b = get_booking_for(request, order_id)
        d = parse_date(request.query_params.get("date", ""))
        if not d:
            raise bad_request("invalid_date", "date must be YYYY-MM-DD")
        puja = {"slug": b.puja_slug, "duration_min": b.duration_min}
        return Response({"date": d.isoformat(),
                         "slots": services.slots_for_date(puja, d, pandit_id=b.pandit_id, ignore_booking=b.pk)})


class BookingRescheduleView(APIView):
    throttle_scope = "booking"

    def post(self, request, order_id):
        b = get_booking_for(request, order_id)
        s = RescheduleSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        user = request.user if request.user and request.user.is_authenticated else None
        b = services.reschedule_booking(b, s.validated_data["date"], s.validated_data["time"], user)
        return Response(booking_json(b, admin=bool(user and user.is_staff)))


class BookingReviewView(APIView):
    throttle_scope = "payment"

    def post(self, request, order_id):
        b = get_booking_for(request, order_id)
        s = ReviewSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        b = services.add_review(b, s.validated_data["rating"], s.validated_data["comment"])
        return Response(booking_json(b), status=201)


class AdminCashView(APIView):
    permission_classes = [IsAdminUser]

    def post(self, request, order_id):
        b = Booking.objects.filter(order_id=order_id).first()
        if not b:
            raise not_found("Booking not found")
        s = CashSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        b = payments.record_cash(b, s.validated_data["collected_by"] == "pandit", request.user)
        return Response(booking_json(b, admin=True))


def _admin_review_json(r):
    b = r.booking
    return {**_review_json(r), "order_id": b.order_id, "customer": b.customer_name, "puja": b.puja_name,
            "pandit": b.pandit.name if b.pandit else "", "created_at": r.created_at}


class AdminReviewListView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        qs = Review.objects.select_related("booking", "booking__pandit")[:200]
        return Response({"results": [_admin_review_json(r) for r in qs]})


class AdminReviewDetailView(APIView):
    permission_classes = [IsAdminUser]

    def patch(self, request, review_id):
        r = Review.objects.filter(pk=review_id).first()
        if not r:
            raise not_found("Review not found")
        s = ReviewUpdateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        r.hidden = s.validated_data["hidden"]
        r.save(update_fields=["hidden"])
        return Response(_admin_review_json(r))


class BookingHistoryView(APIView):
    def get(self, request, order_id):
        b = get_booking_for(request, order_id)
        outbox.process(10)  # make sure just-written events are visible even without a worker
        events = mongo.db().booking_events.find({"order_id": b.order_id}, {"_id": 0, "event_id": 0}).sort("at", 1)
        return Response({"order_id": b.order_id, "events": list(events)})


class MyBookingsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = Booking.objects.filter(user=request.user).select_related("pandit", "review").prefetch_related("payments")
        return Response({"results": [booking_json(b) for b in qs[:100]]})


# ------------------------------------------------------------------ admin
class AdminBookingListView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        qs = Booking.objects.all().select_related("pandit", "review").prefetch_related("payments")
        p = request.query_params
        if p.get("status"):
            qs = qs.filter(status=p["status"])
        for key, lookup in (("date_from", "date__gte"), ("date_to", "date__lte")):
            if p.get(key):
                d = parse_date(p[key])
                if not d:
                    raise bad_request("invalid_date", f"{key} must be YYYY-MM-DD")
                qs = qs.filter(**{lookup: d})
        source = "database"
        q = (p.get("q") or "").strip()[:100]
        if q:
            ids = None
            if search.enabled():
                try:
                    ids = search.search_ids("bookings", q, size=100)
                    source = "elasticsearch"
                except Exception:  # noqa: BLE001
                    ids = None
            if ids is not None:
                qs = qs.filter(order_id__in=ids)
            else:
                qs = qs.filter(Q(order_id__icontains=q) | Q(customer_name__icontains=q) | Q(customer_phone__icontains=q)
                               | Q(city__icontains=q) | Q(puja_name__icontains=q))
        rows = list(qs[:200])
        return Response({"count": len(rows), "source": source, "results": [booking_json(b, admin=True) for b in rows]})


class AdminBookingDetailView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request, order_id):
        b = Booking.objects.filter(order_id=order_id).first()
        if not b:
            raise not_found("Booking not found")
        return Response(booking_json(b, admin=True))


class AdminCompleteView(APIView):
    permission_classes = [IsAdminUser]

    def post(self, request, order_id):
        b = Booking.objects.filter(order_id=order_id).first()
        if not b:
            raise not_found("Booking not found")
        return Response(booking_json(services.complete_booking(b, request.user), admin=True))


class AdminAssignView(APIView):
    permission_classes = [IsAdminUser]

    def post(self, request, order_id):
        b = Booking.objects.filter(order_id=order_id).first()
        if not b:
            raise not_found("Booking not found")
        s = AssignSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        b = services.assign_pandit(b, s.validated_data["pandit_id"], request.user)
        return Response(booking_json(b, admin=True))


class AdminPaymentRefundView(APIView):
    """Refund (or retry a refund) for a cancelled booking; for manual UPI, marks the refund as sent."""
    permission_classes = [IsAdminUser]

    def post(self, request, payment_id):
        p = _payment_or_404(payment_id)
        payments.admin_refund(p.pk)
        return Response(booking_json(Booking.objects.get(pk=p.booking_id), admin=True))


def _payment_or_404(pk):
    try:
        return Payment.objects.get(pk=int(pk))
    except (ValueError, Payment.DoesNotExist):
        raise not_found("Payment not found") from None


class AdminPaymentVerifyView(APIView):
    permission_classes = [IsAdminUser]

    def post(self, request, payment_id):
        p = _payment_or_404(payment_id)
        services.verify_payment(p.pk, request.user)
        return Response(booking_json(Booking.objects.get(pk=p.booking_id), admin=True))


class AdminPaymentRejectView(APIView):
    permission_classes = [IsAdminUser]

    def post(self, request, payment_id):
        p = _payment_or_404(payment_id)
        s = RejectSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        services.reject_payment(p.pk, request.user, s.validated_data["note"])
        return Response(booking_json(Booking.objects.get(pk=p.booking_id), admin=True))


class AdminBlocksView(APIView):
    permission_classes = [IsAdminUser]

    def post(self, request):
        s = BlockSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        end = 24 * 60 if d["end_time"] == "24:00" else to_minutes(d["end_time"])
        if d["pandit_id"] and not Pandit.objects.filter(pk=d["pandit_id"]).exists():
            raise not_found("Pandit not found")
        blocked, taken = services.block_time(d["date_from"], d["date_to"], to_minutes(d["start_time"]), end, d["reason"],
                                             request.user, d["pandit_id"])
        return Response({"blocked_units": len(blocked), "already_taken_units": taken}, status=201)

    def delete(self, request):
        a, b = parse_date(request.query_params.get("date_from", "")), parse_date(request.query_params.get("date_to", ""))
        if not a or not b:
            raise bad_request("invalid_date", "date_from and date_to are required (YYYY-MM-DD)")
        return Response({"removed_units": services.unblock_time(a, b, _pandit_param(request, "pandit_id"))})


class AdminStatsView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        by_status = dict(Booking.objects.values_list("status").annotate(n=Count("id")))
        returned = [Payment.Refund.PENDING, Payment.Refund.PROCESSING, Payment.Refund.PROCESSED]
        collected = (Payment.objects.filter(status=Payment.Status.VERIFIED).exclude(refund_status__in=returned)
                     .aggregate(s=Sum("amount"))["s"] or 0)
        from core.models import OutboxEvent
        refunds_open = Payment.objects.filter(refund_status__in=[Payment.Refund.FAILED, Payment.Refund.MANUAL]).count()
        refunds_open += OutboxEvent.objects.filter(kind="refund", status="failed").count()
        pending = Payment.objects.filter(status=Payment.Status.SUBMITTED).count()
        today = datetime.now(UTC).date()
        upcoming = Booking.objects.filter(status=Booking.Status.CONFIRMED, date__gte=today).count()
        failed = OutboxEvent.objects.filter(status="failed").count()
        from core import backup
        last = backup.list_backups()[:1]
        return Response({"last_backup_at": last[0]["created_at"] if last else None,
                         "bookings_by_status": by_status, "collected_amount": collected,
                         "refunds_needing_attention": refunds_open,
                         "payments_awaiting_verification": pending, "upcoming_confirmed": upcoming,
                         "failed_background_jobs": failed})


class EnquiryCreateView(APIView):
    throttle_scope = "enquiry"

    def post(self, request):
        s = enquiry.EnquirySerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        user = request.user if request.user and request.user.is_authenticated else None
        if user is None and not captcha.verify(d.get("captcha_id"), d.get("captcha_answer")):
            raise bad_request("captcha_failed", "Captcha is missing, wrong or expired. Please try again.")
        return Response({"enquiry_id": enquiry.create(d, user)["enquiry_id"],
                         "message": "Thank you! Pandit Ji will contact you shortly."}, status=201)


class AdminEnquiryListView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        status = request.query_params.get("status")
        if status and status not in enquiry.STATUSES:
            raise bad_request("invalid_status", f"status must be one of {enquiry.STATUSES}")
        rows = enquiry.list_all(status)
        return Response({"count": len(rows), "results": rows})


class AdminEnquiryDetailView(APIView):
    permission_classes = [IsAdminUser]

    def patch(self, request, enquiry_id):
        s = enquiry.EnquiryUpdateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        if not s.validated_data:
            raise bad_request("empty_update", "Nothing to update")
        return Response(enquiry.update(enquiry_id, dict(s.validated_data)))


class AdminBackupListView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        from core import backup
        return Response({"retention_days": settings.BACKUP["RETENTION_DAYS"], "results": backup.list_backups()})

    def post(self, request):
        from core import backup
        meta = backup.create_backup("manual", f"admin:{request.user.pk}")
        backup.prune_backups()
        return Response(meta, status=201)


class AdminBackupDownloadView(APIView):
    """Download a snapshot (.json.gz) to keep an off-site copy. Contains personal data: admin only."""
    permission_classes = [IsAdminUser]

    def get(self, request, backup_id):
        from django.http import HttpResponse

        from core import backup
        if not backup.get_meta(backup_id):
            raise not_found("Backup not found")
        resp = HttpResponse(backup.read_blob(backup_id), content_type="application/gzip")
        resp["Content-Disposition"] = f'attachment; filename="pooja-backup-{backup_id}.json.gz"'
        return resp


class AdminReindexView(APIView):
    """Rebuild the Elasticsearch indices from MongoDB and Postgres (repair after ES downtime)."""
    permission_classes = [IsAdminUser]

    def post(self, request):
        from django.core.management import call_command
        if not search.enabled():
            raise ApiError(409, "search_disabled", "Elasticsearch is not configured")
        out = io.StringIO()
        call_command("reindex", stdout=out)
        return Response({"detail": out.getvalue().strip()})


