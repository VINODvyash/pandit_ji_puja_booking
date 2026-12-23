from rest_framework import serializers

from accounts.serializers import PhoneField
from catalog import store
from core.timeutil import today_ist

from .models import Pandit


class PanditPublicSerializer(serializers.ModelSerializer):
    """What anyone may see. The phone number is deliberately left out."""

    rating = serializers.SerializerMethodField()

    class Meta:
        model = Pandit
        fields = ["id", "name", "city", "bio", "experience_years", "languages", "expertise",
                  "photo_url", "rating"]

    def get_rating(self, p):
        """{average, count} from completed pujas; the views annotate these."""
        count = getattr(p, "rating_count", 0)
        return {"average": round(p.rating_average, 1), "count": count} if count else {"average": None, "count": 0}


class PanditAdminSerializer(serializers.ModelSerializer):
    phone = PhoneField(max_length=20)
    languages = serializers.ListField(child=serializers.CharField(max_length=40), required=False, max_length=15)
    expertise = serializers.ListField(child=serializers.RegexField(r"^[a-z0-9-]{2,60}$"), allow_empty=False, max_length=100)

    has_login = serializers.SerializerMethodField()

    leave = serializers.SerializerMethodField()

    def get_leave(self, p):
        return [x.date.isoformat() for x in p.leave_days.filter(date__gte=today_ist())]

    def get_has_login(self, p):
        return p.user_id is not None

    def update(self, instance, validated_data):
        if validated_data.get("phone", instance.phone) != instance.phone:
            instance.user = None  # the login belonged to the old number; create a new one
        return super().update(instance, validated_data)

    class Meta:
        model = Pandit
        fields = ["share_percent", "has_login", "leave", "id", "name", "phone", "city", "bio", "experience_years", "languages",
                  "expertise", "photo_url",
                  "active", "sort_order"]

    def validate_phone(self, value):
        others = Pandit.objects.filter(phone=value)
        if self.instance:
            others = others.exclude(pk=self.instance.pk)
        if others.exists():
            raise serializers.ValidationError("A Pandit with this phone already exists")
        return value

    def validate_expertise(self, value):
        known = {p["slug"] for p in store.list_pujas(include_inactive=True)}
        unknown = sorted(set(value) - known)
        if unknown:
            raise serializers.ValidationError(f"Unknown puja: {', '.join(unknown)}")
        return sorted(set(value))

    def validate_photo_url(self, value):
        if value and not value.startswith("https://"):
            raise serializers.ValidationError("Use an https:// address")
        return value
