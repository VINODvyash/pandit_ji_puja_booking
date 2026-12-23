from django.conf import settings
from django.core.validators import MaxValueValidator
from django.db import models


class Pandit(models.Model):
    """A Pandit Ji the business can send. `expertise` lists the puja slugs (from the catalog) he performs."""
    name = models.CharField(max_length=80)
    phone = models.CharField(max_length=16, unique=True)  # also used for WhatsApp; never shown publicly
    city = models.CharField(max_length=80, blank=True)
    bio = models.CharField(max_length=1000, blank=True)
    experience_years = models.PositiveSmallIntegerField(default=0)
    languages = models.JSONField(default=list, blank=True)
    expertise = models.JSONField(default=list)
    photo_url = models.URLField(blank=True)
    active = models.BooleanField(default=True)
    sort_order = models.IntegerField(default=100)
    # login for the Pandit's own screen; the owner creates it from the dashboard
    user = models.OneToOneField(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="pandit_profile")
    share_percent = models.PositiveSmallIntegerField(default=0, validators=[MaxValueValidator(100)])  # of each total
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["sort_order", "name", "id"]

    def __str__(self):
        return self.name


class Leave(models.Model):
    """A whole day off. Kept apart from slot locks so that moving or cancelling a booking never erases it."""
    pandit = models.ForeignKey(Pandit, on_delete=models.CASCADE, related_name="leave_days")
    date = models.DateField()
    reason = models.CharField(max_length=80, blank=True)

    class Meta:
        ordering = ["date"]
        constraints = [models.UniqueConstraint(fields=["pandit", "date"], name="one_leave_per_day")]


class Payout(models.Model):
    """Money that settles what the business owes a Pandit. Negative amounts are corrections."""

    class Method(models.TextChoices):
        UPI = "upi"
        BANK = "bank"
        CASH = "cash"
        CASH_COLLECTED = "cash_collected"  # he kept the balance the customer paid him
        CORRECTION = "correction"

    pandit = models.ForeignKey(Pandit, on_delete=models.PROTECT, related_name="payouts")
    booking = models.ForeignKey("bookings.Booking", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    amount = models.IntegerField()
    method = models.CharField(max_length=15, choices=Method.choices)
    reference = models.CharField(max_length=100, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
