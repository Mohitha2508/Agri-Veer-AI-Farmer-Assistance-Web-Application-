from rest_framework import serializers

from .models import IrrigationRecommendation


class IrrigationInputSerializer(serializers.Serializer):
    crop = serializers.CharField(max_length=40)
    soil_type = serializers.CharField(max_length=20)
    growth_stage = serializers.CharField(max_length=30)
    soil_moisture = serializers.FloatField(min_value=0, max_value=100, help_text="Volumetric soil moisture, %")
    temperature = serializers.FloatField(min_value=-10, max_value=55, required=False, help_text="°C (optional when using the forecast)")
    rainfall_forecast_mm = serializers.FloatField(min_value=0, max_value=1000, required=False, default=0,
                                                  help_text="Expected rain over the next 3 days, mm")
    et0_mm = serializers.FloatField(min_value=0, max_value=20, required=False, allow_null=True)
    area_acres = serializers.FloatField(min_value=0.01, max_value=10000, required=False, allow_null=True)
    use_weather_forecast = serializers.BooleanField(default=False,
                                                    help_text="Fill temperature, rain and ET0 from Open-Meteo for the profile location")

    def validate(self, attrs):
        if not attrs.get("use_weather_forecast") and attrs.get("temperature") is None:
            raise serializers.ValidationError({"temperature": "Temperature is required unless the weather forecast is used."})
        return attrs


class IrrigationRecommendationSerializer(serializers.ModelSerializer):
    class Meta:
        model = IrrigationRecommendation
        exclude = ["user"]
