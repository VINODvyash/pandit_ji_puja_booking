import re

from rest_framework import serializers


class PackageSerializer(serializers.Serializer):
    key = serializers.RegexField(r"^[a-z0-9-]{2,30}$")
    name = serializers.CharField(max_length=80)
    price = serializers.IntegerField(min_value=0, max_value=10_000_000)
    includes_materials = serializers.BooleanField(default=False)
    includes = serializers.ListField(child=serializers.CharField(max_length=120), required=False, default=list)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


class AddOnSerializer(serializers.Serializer):
    key = serializers.RegexField(r"^[a-z0-9-]{2,30}$")
    name = serializers.CharField(max_length=80)
    price = serializers.IntegerField(min_value=0, max_value=1_000_000)
    included_in_full = serializers.BooleanField(default=False)


class PujaWriteSerializer(serializers.Serializer):
    slug = serializers.RegexField(r"^[a-z0-9-]{2,60}$")
    name = serializers.CharField(max_length=100)
    category = serializers.ChoiceField(["puja", "ritual"])
    description = serializers.CharField(max_length=1000)
    duration_min = serializers.IntegerField(min_value=30, max_value=720)
    duration_label = serializers.CharField(max_length=40, required=False, allow_blank=True, default="")
    base_price = serializers.IntegerField(min_value=0, max_value=10_000_000)
    materials = serializers.ListField(child=serializers.CharField(max_length=120), default=list)
    tags = serializers.ListField(child=serializers.CharField(max_length=40), default=list)
    packages = PackageSerializer(many=True, allow_empty=False)
    add_ons = AddOnSerializer(many=True, default=list)
    active = serializers.BooleanField(default=True)
    sort_order = serializers.IntegerField(default=100)

    def validate(self, data):
        for field in ("packages", "add_ons"):
            keys = [x["key"] for x in data.get(field, [])]
            if len(keys) != len(set(keys)):
                raise serializers.ValidationError({field: "keys must be unique"})
        return data


class PujaPatchSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100, required=False)
    category = serializers.ChoiceField(["puja", "ritual"], required=False)
    description = serializers.CharField(max_length=1000, required=False)
    duration_min = serializers.IntegerField(min_value=30, max_value=720, required=False)
    duration_label = serializers.CharField(max_length=40, required=False, allow_blank=True)
    base_price = serializers.IntegerField(min_value=0, max_value=10_000_000, required=False)
    materials = serializers.ListField(child=serializers.CharField(max_length=120), required=False)
    tags = serializers.ListField(child=serializers.CharField(max_length=40), required=False)
    packages = PackageSerializer(many=True, allow_empty=False, required=False)
    add_ons = AddOnSerializer(many=True, required=False)
    active = serializers.BooleanField(required=False)
    sort_order = serializers.IntegerField(required=False)


_SLUG = re.compile(r"^[a-z0-9-]{2,60}$")


def valid_slug(s):
    return bool(isinstance(s, str) and _SLUG.fullmatch(s))
