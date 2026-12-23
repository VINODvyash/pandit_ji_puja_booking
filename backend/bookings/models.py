from django.conf import settings
from django.db import models


class Booking(models.Model):
    class Status(models.TextChoices):
        PENDING_PAYMENT = "pending_payment"
        PAYMENT_SUBMITTED = "payment_submitted"
        CONFIRMED = "confirmed"
        COMPLETED = "completed"
        CANCELLED = "cancelled"
        EXPIRED = "expired"

    order_id = models.CharField(max_length=11, unique=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                             related_name="bookings")
    access_token_hash = models.CharField(max_length=64)

    pandit = models.ForeignKey("pandits.Pandit", null=True, blank=True, on_delete=models.PROTECT,
                               related_name="bookings")

    customer_name = models.CharField(max_length=80)
    customer_phone = models.CharField(max_length=16)
    customer_email = models.EmailField(blank=True)

    puja_slug = models.CharField(max_length=60, db_index=True)
    puja_name = models.CharField(max_length=100)
    package_key = models.CharField(max_length=30)
    package_name = models.CharField(max_length=80)
    package_price = models.PositiveIntegerField()
    includes_materials = models.BooleanField(default=False)
    add_ons = models.JSONField(default=list)  # price snapshot: [{key, name, price}]
    festival = models.CharField(max_length=60, blank=True)
    notes = models.CharField(max_length=500, blank=True)

    address_line1 = models.CharField(max_length=200)
    address_line2 = models.CharField(max_length=200, blank=True)
    city = models.CharField(max_length=80)
    state = models.CharField(max_length=80)
    pincode = models.CharField(max_length=6)
    landmark = models.CharField(max_length=120, blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)

    date = models.DateField(db_index=True)  # IST calendar date
    time = models.CharField(max_length=5)  # IST 'HH:MM'
    start_at = models.DateTimeField(db_index=True)
    end_at = models.DateTimeField()
    duration_min = models.PositiveIntegerField()

    subtotal = models.PositiveIntegerField()
    total = models.PositiveIntegerField()
    advance_percent = models.PositiveSmallIntegerField()
    advance_amount = models.PositiveIntegerField()
    balance_amount = models.PositiveIntegerField()
    paid_amount = models.PositiveIntegerField(default=0)

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING_PAYMENT, db_index=True)
    hold_expires_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancel_reason = models.CharField(max_length=200, blank=True)
    refund_due = models.BooleanField(default=False)
    reminder_sent_at = models.DateTimeField(null=True, blank=True)
    reschedule_count = models.PositiveSmallIntegerField(default=0)
    pandit_share = models.PositiveIntegerField(null=True, blank=True)  # fixed when the puja is completed
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=models.Q(advance_amount__lte=models.F("total")), name="advance_lte_total"),
            models.CheckConstraint(condition=models.Q(paid_amount__lte=models.F("total")), name="paid_lte_total"),
        ]

    def __str__(self):
        return self.order_id


class Payment(models.Model):
    class Kind(models.TextChoices):
        ADVANCE = "advance"
        BALANCE = "balance"

    class Status(models.TextChoices):
        SUBMITTED = "submitted"
        VERIFIED = "verified"
        REJECTED = "rejected"

    class Refund(models.TextChoices):
        PENDING = "pending"  # queued
        PROCESSING = "processing"  # accepted by the gateway
        PROCESSED = "processed"
        FAILED = "failed"
        MANUAL = "manual"  # paid by manual UPI: the owner must send it back

    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name="payments")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    amount = models.PositiveIntegerField()
    method = models.CharField(max_length=10, default="upi")
    utr = models.CharField(max_length=30, unique=True)  # bank reference; unique so one transfer pays once
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.SUBMITTED, db_index=True)
    gateway_order_id = models.CharField(max_length=40, blank=True)
    refund_status = models.CharField(max_length=10, choices=Refund.choices, blank=True)
    refund_id = models.CharField(max_length=40, blank=True)
    refund_attempt = models.PositiveSmallIntegerField(default=0)
    note = models.CharField(max_length=200, blank=True)
    submitted_at = models.DateTimeField(auto_now_add=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")

    class Meta:
        ordering = ["id"]


class GatewayOrder(models.Model):
    """A Razorpay order opened for a booking. Payments are matched to bookings through this."""
    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name="gateway_orders")
    kind = models.CharField(max_length=10, choices=Payment.Kind.choices)
    amount = models.PositiveIntegerField()  # rupees
    order_ref = models.CharField(max_length=40, unique=True)
    paid = models.BooleanField(default=False)
    checked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class SlotLock(models.Model):
    """One row per 30-minute unit of one Pandit's time. The UNIQUE constraint on (pandit, unit) is what makes
    double booking impossible, even with simultaneous requests. pandit=NULL is a block for everyone."""
    unit = models.CharField(max_length=15, db_index=True)  # e.g. 2026-12-20T0900
    pandit = models.ForeignKey("pandits.Pandit", null=True, blank=True, on_delete=models.CASCADE,
                               related_name="locks")
    booking = models.ForeignKey(Booking, null=True, blank=True, on_delete=models.CASCADE, related_name="locks")
    expires_at = models.DateTimeField(null=True, blank=True)  # set while awaiting payment
    reason = models.CharField(max_length=120, blank=True)  # for admin blocks (booking is NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["pandit", "unit"], name="one_lock_per_pandit_unit",
                                               nulls_distinct=False)]


class Review(models.Model):
    booking = models.OneToOneField(Booking, on_delete=models.CASCADE, related_name="review")
    rating = models.PositiveSmallIntegerField()
    comment = models.CharField(max_length=500, blank=True)  # seen by the owner only
    hidden = models.BooleanField(default=False)  # left out of the public average
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        constraints = [models.CheckConstraint(condition=models.Q(rating__gte=1, rating__lte=5), name="rating_1_to_5")]


class Captcha(models.Model):
    id = models.UUIDField(primary_key=True)
    answer_hash = models.CharField(max_length=64)
    attempts = models.PositiveSmallIntegerField(default=0)
    expires_at = models.DateTimeField()
