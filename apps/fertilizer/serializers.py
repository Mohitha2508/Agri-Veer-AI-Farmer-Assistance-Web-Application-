from rest_framework import serializers

from apps.farmers.models import SOIL_TYPES

from .models import FertilizerRecommendation


class FertilizerInputSerializer(serializers.Serializer):
    crop = serializers.CharField(max_length=40)
    growth_stage = serializers.CharField(max_length=30)
    soil_type = serializers.ChoiceField(choices=SOIL_TYPES, required=False, allow_blank=True, default="")
    nitrogen = serializers.FloatField(min_value=0, max_value=2000, help_text="Available N, kg/ha (soil test)")
    phosphorus = serializers.FloatField(min_value=0, max_value=500, help_text="Available P, kg/ha")
    potassium = serializers.FloatField(min_value=0, max_value=2000, help_text="Available K, kg/ha")
    ph = serializers.FloatField(min_value=3, max_value=11)


class FertilizerRecommendationSerializer(serializers.ModelSerializer):
    class Meta:
        model = FertilizerRecommendation
        exclude = ["user"]
