"""Django admin: a ready-made back office for Pandit Ji (verify payments, see bookings). Open /admin/ and log in
with the admin phone number and password."""
from django.contrib import admin, messages

from . import services
from .models import Booking, GatewayOrder, Payment, SlotLock


class PaymentInline(admin.TabularInline):
    model = Payment
    extra = 0
    readonly_fields = ["kind", "amount", "utr", "status", "submitted_at", "verified_at", "verified_by"]
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ["order_id", "customer_name", "customer_phone", "puja_name", "pandit", "start_at", "status", "total", "paid_amount"]
    list_filter = ["status", "puja_slug", "date"]
    search_fields = ["order_id", "customer_name", "customer_phone", "city"]
    date_hierarchy = "date"
    inlines = [PaymentInline]
    readonly_fields = [f.name for f in Booking._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ["id", "booking", "kind", "amount", "method", "utr", "status", "refund_status", "submitted_at"]
    list_filter = ["status", "kind", "method", "refund_status"]
    # money records change only through the actions below (and the gateway), never by hand
    readonly_fields = [f.name for f in Payment._meta.fields]
    search_fields = ["utr", "booking__order_id", "booking__customer_name"]
    actions = ["verify_selected", "reject_selected"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description="Verify selected payments (confirms the booking)")
    def verify_selected(self, request, queryset):
        for p in queryset.filter(status=Payment.Status.SUBMITTED):
            try:
                services.verify_payment(p.pk, request.user)
                self.message_user(request, f"{p.utr}: verified", messages.SUCCESS)
            except Exception as exc:  # noqa: BLE001
                self.message_user(request, f"{p.utr}: {getattr(exc, 'message', exc)}", messages.ERROR)

    @admin.action(description="Reject selected payments (customer can resubmit)")
    def reject_selected(self, request, queryset):
        for p in queryset.filter(status=Payment.Status.SUBMITTED):
            try:
                services.reject_payment(p.pk, request.user, "rejected in admin")
                self.message_user(request, f"{p.utr}: rejected", messages.WARNING)
            except Exception as exc:  # noqa: BLE001
                self.message_user(request, f"{p.utr}: {getattr(exc, 'message', exc)}", messages.ERROR)


@admin.register(SlotLock)
class SlotLockAdmin(admin.ModelAdmin):
    list_display = ["unit", "pandit", "booking", "reason", "expires_at"]
    search_fields = ["unit", "reason"]


@admin.register(GatewayOrder)
class GatewayOrderAdmin(admin.ModelAdmin):
    list_display = ["order_ref", "booking", "kind", "amount", "paid", "created_at"]
    search_fields = ["order_ref", "booking__order_id"]
    readonly_fields = [f.name for f in GatewayOrder._meta.fields]

    def has_add_permission(self, request):
        return False
