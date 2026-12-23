"""The Pandit's own screen, and the owner's tools for Pandit logins and payouts."""
from datetime import timedelta

from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework import serializers
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from bookings import notify, services
from bookings.models import Booking
from core.errors import ApiError, bad_request, conflict, not_found
from core.timeutil import parse_date, today_ist

from .models import Leave, Pandit, Payout


class PasswordSerializer(serializers.Serializer):
    password = serializers.CharField(max_length=128, trim_whitespace=False)
    replace = serializers.BooleanField(required=False, default=False)

    def validate_password(self, v):
        validate_password(v)
        return v


class PayoutSerializer(serializers.Serializer):
    amount = serializers.IntegerField(min_value=-10_000_000, max_value=10_000_000)
    method = serializers.ChoiceField(["upi", "bank", "cash", "correction"])
    reference = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")

    def validate(self, d):
        if d["amount"] == 0:
            raise serializers.ValidationError("amount cannot be zero")
        if d["method"] == "correction" and not d["reference"]:
            raise serializers.ValidationError("Say why in the reference")
        if d["method"] != "correction" and d["amount"] < 0:
            raise serializers.ValidationError("Only a correction can be negative")
        return d


class LeaveSerializer(serializers.Serializer):
    date_from = serializers.DateField()
    date_to = serializers.DateField()
    reason = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")

    def validate(self, d):
        if d["date_from"] < today_ist():
            raise serializers.ValidationError("Leave cannot start in the past")
        if d["date_to"] < d["date_from"]:
            raise serializers.ValidationError("date_to must not be before date_from")
        if (d["date_to"] - d["date_from"]).days > 60:
            raise serializers.ValidationError("At most 60 days at once")
        return d


def ledger(p):
    earned = p.bookings.filter(status=Booking.Status.COMPLETED).aggregate(s=Sum("pandit_share"))["s"] or 0
    settled = p.payouts.aggregate(s=Sum("amount"))["s"] or 0
    return {"share_percent": p.share_percent, "earned": earned, "settled": settled,
            "owed": earned - settled,  # negative: the Pandit holds money that belongs to the business
            "payouts": [{"id": x.pk, "amount": x.amount, "method": x.method, "reference": x.reference,
                         "created_at": x.created_at} for x in p.payouts.all()[:100]]}


def _job(b):
    out = {"order_id": b.order_id, "status": b.status, "puja": b.puja_name, "package": b.package_name,
           "add_ons": [a["name"] for a in b.add_ons], "start_at": b.start_at, "duration_min": b.duration_min,
           "city": b.city, "share": b.pandit_share}
    if b.status == Booking.Status.CONFIRMED:  # contact details only while there is a job to do
        out.update(customer={"name": b.customer_name, "phone": b.customer_phone}, notes=b.notes,
                   address=notify.address_text(b), map_url=notify.maps_url(b), balance_due=b.total - b.paid_amount)
    return out


def _leave_days(p):
    return [{"date": x.date.isoformat(), "reason": x.reason} for x in p.leave_days.filter(date__gte=today_ist())]


def _me(request):
    p = Pandit.objects.filter(user=request.user, active=True).first()
    if not p:
        raise ApiError(403, "not_a_pandit", "This account is not a Pandit login")
    return p


class PanditHomeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        p = _me(request)
        upcoming = p.bookings.filter(status=Booking.Status.CONFIRMED).order_by("start_at")[:100]
        done = p.bookings.filter(status=Booking.Status.COMPLETED).order_by("-start_at")[:50]
        return Response({"name": p.name, "upcoming": [_job(b) for b in upcoming], "completed": [_job(b) for b in done],
                         "leave": _leave_days(p), "earnings": ledger(p)})


class PanditLeaveView(APIView):
    """Whole days off. Existing bookings stay: the owner is told so they can be reassigned."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        p = _me(request)
        s = LeaveSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        with transaction.atomic():
            days = (d["date_to"] - d["date_from"]).days + 1
            Leave.objects.bulk_create([Leave(pandit=p, date=d["date_from"] + timedelta(days=n), reason=d["reason"])
                                       for n in range(days)], ignore_conflicts=True)
            clashes = sorted(p.bookings.filter(status__in=services.ACTIVE, date__range=(d["date_from"], d["date_to"]))
                             .values_list("order_id", flat=True))
            if clashes:
                notify.leave_clash(p, clashes)
        return Response({"leave": _leave_days(p), "bookings_to_reassign": clashes}, status=201)

    def delete(self, request):
        p = _me(request)
        a, b = parse_date(request.query_params.get("date_from", "")), parse_date(request.query_params.get("date_to", ""))
        if not a or not b or b < a or (b - a).days > 60:
            raise bad_request("invalid_date", "Give date_from and date_to (YYYY-MM-DD)")
        p.leave_days.filter(date__range=(a, b)).delete()
        return Response({"leave": _leave_days(p)})


def _pandit_or_404(pk):
    p = Pandit.objects.filter(pk=pk).first()
    if not p:
        raise not_found("Pandit not found")
    return p


class AdminPanditLoginView(APIView):
    """Set (or reset) the password a Pandit uses with his mobile number; DELETE removes his access.
    Taking over an account that already exists needs `replace: true`, so a mistyped number cannot do it silently."""
    permission_classes = [IsAdminUser]

    def post(self, request, pandit_id):
        p = _pandit_or_404(pandit_id)
        s = PasswordSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        password = s.validated_data["password"]
        with transaction.atomic():
            user = User.objects.filter(phone=p.phone).first()
            if user and user.is_staff:
                raise conflict("owner_account", "This number is a dashboard account. Use a different number.")
            if user and user.pk != p.user_id and not s.validated_data["replace"]:
                raise conflict("account_exists", f"An account for {p.phone} already exists ({user.name}, "
                               f"{user.bookings.count()} bookings).")
            if user:
                # whoever registered this number before loses access: the password changes and sessions end
                user.set_password(password)
                user.failed_logins, user.locked_until, user.is_active = 0, None, True
                user.save()
            else:
                user = User.objects.create_user(phone=p.phone, password=password, name=p.name)
            p.user = user
            p.save(update_fields=["user"])
        return Response({"has_login": True, "phone": p.phone})

    def delete(self, request, pandit_id):
        p = _pandit_or_404(pandit_id)
        p.user = None  # the Pandit screen checks this link on every request; the account itself is left alone
        p.save(update_fields=["user"])
        return Response(status=204)


class AdminPayoutView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request, pandit_id):
        return Response(ledger(_pandit_or_404(pandit_id)))

    def post(self, request, pandit_id):
        p = _pandit_or_404(pandit_id)
        s = PayoutSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        with transaction.atomic():
            Pandit.objects.select_for_update().get(pk=p.pk)
            recent = timezone.now() - timedelta(minutes=1)
            if p.payouts.filter(created_at__gte=recent, **s.validated_data).exists():
                raise conflict("duplicate_payout", "This was just recorded. To record it again, change the reference.")
            Payout.objects.create(pandit=p, created_by=request.user, **s.validated_data)
        return Response(ledger(p), status=201)
