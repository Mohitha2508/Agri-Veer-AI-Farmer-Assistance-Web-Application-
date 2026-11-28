from rest_framework import serializers

from .models import PriceForecast


class PriceForecastInputSerializer(serializers.Serializer):
    commodity = serializers.CharField(max_length=60)
    market = serializers.CharField(max_length=80)
    horizon_weeks = serializers.IntegerField(min_value=1, max_value=12, default=4)
    history_weeks = serializers.IntegerField(min_value=8, max_value=520, default=104)
    save = serializers.BooleanField(default=True)


class PriceForecastSerializer(serializers.ModelSerializer):
    class Meta:
        model = PriceForecast
        exclude = ["user"]
