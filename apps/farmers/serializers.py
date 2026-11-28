from rest_framework import serializers

from .models import FarmerProfile, SoilRecord


class FarmerProfileSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(source="user.full_name", max_length=150, required=False)
    email = serializers.EmailField(source="user.email", read_only=True)
    completeness = serializers.IntegerField(read_only=True)

    class Meta:
        model = FarmerProfile
        fields = ["full_name", "email", "phone", "location_name", "latitude", "longitude", "land_area_acres",
                  "preferred_crops", "soil_type", "soil_notes", "completeness", "updated_at"]
        read_only_fields = ["updated_at"]

    def validate_phone(self, v):
        v = (v or "").strip()
        if v and not all(c.isdigit() or c in "+- " for c in v):
            raise serializers.ValidationError("Phone may only contain digits, spaces, + and -.")
        return v

    def validate(self, attrs):
        lat = attrs.get("latitude", getattr(self.instance, "latitude", None))
        lon = attrs.get("longitude", getattr(self.instance, "longitude", None))
        if (lat is None) != (lon is None):
            raise serializers.ValidationError("Provide both latitude and longitude, or neither.")
        return attrs

    def update(self, instance, validated):
        user_data = validated.pop("user", {})
        if "full_name" in user_data:
            instance.user.full_name = user_data["full_name"]
            instance.user.save(update_fields=["full_name"])
        return super().update(instance, validated)


class SoilRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = SoilRecord
        exclude = ["user"]
        read_only_fields = ["created_at"]
