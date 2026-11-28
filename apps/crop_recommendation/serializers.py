from rest_framework import serializers

from apps.farmers.models import SOIL_TYPES

from .models import CropRecommendation


class CropInputSerializer(serializers.Serializer):
    nitrogen = serializers.FloatField(min_value=0, max_value=300, help_text="N on the training-data scale (typ. 0-140)")
    phosphorus = serializers.FloatField(min_value=0, max_value=300, help_text="P (typ. 5-145)")
    potassium = serializers.FloatField(min_value=0, max_value=300, help_text="K (typ. 5-205)")
    ph = serializers.FloatField(min_value=0, max_value=14)
    temperature = serializers.FloatField(min_value=-10, max_value=60, help_text="°C")
    humidity = serializers.FloatField(min_value=0, max_value=100, help_text="%")
    rainfall = serializers.FloatField(min_value=0, max_value=5000, help_text="mm")
    soil_type = serializers.ChoiceField(choices=SOIL_TYPES, required=False, allow_blank=True)


class CropRecommendationSerializer(serializers.ModelSerializer):
    class Meta:
        model = CropRecommendation
        exclude = ["user"]
