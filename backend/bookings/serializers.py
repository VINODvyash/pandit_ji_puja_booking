from rest_framework import serializers

from accounts.serializers import PhoneField


class CustomerSerializer(serializers.Serializer):
    name = serializers.CharField(min_length=2, max_length=80)
    phone = PhoneField(max_length=20)
    email = serializers.EmailField(required=False, allow_blank=True, allow_null=True)


class AddressSerializer(serializers.Serializer):
    line1 = serializers.CharField(min_length=3, max_length=200)
    line2 = serializers.CharField(max_length=200, required=False, allow_blank=True)
    city = serializers.CharField(min_length=2, max_length=80)
    state = serializers.CharField(min_length=2, max_length=80)
    pincode = serializers.RegexField(r"^\d{6}$", error_messages={"invalid": "Enter a 6-digit PIN code"})
    landmark = serializers.CharField(max_length=120, required=False, allow_blank=True)
    lat = serializers.DecimalField(max_digits=9, decimal_places=6, min_value=-90, max_value=90, required=False)
    lng = serializers.DecimalField(max_digits=9, decimal_places=6, min_value=-180, max_value=180, required=False)

    def validate(self, d):
        if ("lat" in d) != ("lng" in d):
            raise serializers.ValidationError("Provide both lat and lng, or neither")
        return d


class QuoteSerializer(serializers.Serializer):
    puja = serializers.RegexField(r"^[a-z0-9-]{2,60}$")
    package = serializers.RegexField(r"^[a-z0-9-]{2,30}$", required=False)
    add_ons = serializers.ListField(child=serializers.RegexField(r"^[a-z0-9-]{2,30}$"), required=False,
                                    max_length=10, default=list)
    festival = serializers.CharField(max_length=60, required=False, allow_blank=True)


class BookingCreateSerializer(QuoteSerializer):
    pandit = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    date = serializers.DateField()
    time = serializers.RegexField(r"^([01]\d|2[0-3]):[0-5]\d$")
    customer = CustomerSerializer()
    address = AddressSerializer()
    notes = serializers.CharField(max_length=500, required=False, allow_blank=True)
    captcha_id = serializers.CharField(max_length=64, required=False)
    captcha_answer = serializers.CharField(max_length=20, required=False)


class PaymentSubmitSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(["advance", "balance"], default="advance")
    utr = serializers.CharField(max_length=40)


class CancelSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")


class AdminCancelSerializer(CancelSerializer):
    refund = serializers.BooleanField(required=False, default=True)


class CheckoutSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(["advance", "balance"], default="advance")


class CheckoutVerifySerializer(serializers.Serializer):
    razorpay_order_id = serializers.RegexField(r"^order_[A-Za-z0-9]{6,30}$")
    razorpay_payment_id = serializers.RegexField(r"^pay_[A-Za-z0-9]{6,26}$")
    razorpay_signature = serializers.RegexField(r"^[a-f0-9]{64}$")


class AssignSerializer(serializers.Serializer):
    pandit_id = serializers.IntegerField(min_value=1)


class RejectSerializer(serializers.Serializer):
    note = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")


class BlockSerializer(serializers.Serializer):
    pandit_id = serializers.IntegerField(min_value=1, required=False, allow_null=True, default=None)
    date_from = serializers.DateField()
    date_to = serializers.DateField()
    start_time = serializers.RegexField(r"^([01]\d|2[0-3]):[0-5]\d$", default="00:00")
    end_time = serializers.RegexField(r"^([01]\d|2[0-3]):[0-5]\d$|^24:00$", default="24:00")
    reason = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")

    def validate(self, d):
        if d["date_to"] < d["date_from"]:
            raise serializers.ValidationError("date_to must not be before date_from")
        if (d["date_to"] - d["date_from"]).days > 60:
            raise serializers.ValidationError("Block at most 60 days at once")
        if d["start_time"] >= d["end_time"]:
            raise serializers.ValidationError("start_time must be before end_time")
        return d


class RescheduleSerializer(serializers.Serializer):
    date = serializers.DateField()
    time = serializers.RegexField(r"^([01]\d|2[0-3]):[0-5]\d$")


class ReviewSerializer(serializers.Serializer):
    rating = serializers.IntegerField(min_value=1, max_value=5)
    comment = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class ReviewUpdateSerializer(serializers.Serializer):
    hidden = serializers.BooleanField()


class CashSerializer(serializers.Serializer):
    collected_by = serializers.ChoiceField(["business", "pandit"])
