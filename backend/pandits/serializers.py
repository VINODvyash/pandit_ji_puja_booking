from rest_framework import serializers

from accounts.serializers import PhoneField
from catalog import store

from .models import Pandit


class PanditPublicSerializer(serializers.ModelSerializer):
    """What anyone may see. The phone number is deliberately left out."""

    class Meta:
        model = Pandit
        fields = ["id", "name", "city", "bio", "experience_years", "languages", "expertise", "photo_url"]


class PanditAdminSerializer(serializers.ModelSerializer):
    phone = PhoneField(max_length=20)
    languages = serializers.ListField(child=serializers.CharField(max_length=40), required=False, max_length=15)
    expertise = serializers.ListField(child=serializers.RegexField(r"^[a-z0-9-]{2,60}$"), allow_empty=False, max_length=100)

    class Meta:
        model = Pandit
        fields = ["id", "name", "phone", "city", "bio", "experience_years", "languages", "expertise", "photo_url",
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
