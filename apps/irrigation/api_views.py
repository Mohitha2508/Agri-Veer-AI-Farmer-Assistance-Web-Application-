from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from apps.core.api import InvalidInput, call_service
from apps.core.responses import ok
from services import irrigation_service, weather_service

from .models import IrrigationRecommendation
from .serializers import IrrigationInputSerializer


class IrrigationOptionsAPI(APIView):
    @extend_schema(responses=OpenApiTypes.OBJECT, tags=["irrigation"], summary="Supported crops, soils and growth stages")
    def get(self, request):
        return ok({"crops": dict(irrigation_service.crop_choices()), "soil_types": dict(irrigation_service.soil_choices()),
                   "growth_stages": dict(irrigation_service.stage_choices())})


class IrrigationRecommendAPI(APIView):
    @extend_schema(responses=OpenApiTypes.OBJECT, request=IrrigationInputSerializer, tags=["irrigation"], summary="Irrigation recommendation")
    def post(self, request):
        ser = IrrigationInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = dict(ser.validated_data)
        weather_used = None
        if d.pop("use_weather_forecast"):
            prof = request.user.profile
            if not prof.has_coordinates:
                raise InvalidInput("Save your farm coordinates in your profile to use the weather forecast.")
            wx = call_service(weather_service.get_forecast, prof.latitude, prof.longitude)
            days = wx["daily"][:3]
            d["rainfall_forecast_mm"] = round(sum(x["precipitation_mm"] or 0 for x in days), 1)
            et0 = [x["et0_mm"] for x in days if x["et0_mm"] is not None]
            d["et0_mm"] = round(sum(et0) / len(et0), 2) if et0 else None
            if d.get("temperature") is None:
                d["temperature"] = wx["current"]["temperature_c"]
            weather_used = {"source": wx["source"], "fetched_at": wx["fetched_at"],
                            "rainfall_next_3_days_mm": d["rainfall_forecast_mm"], "et0_mm": d["et0_mm"],
                            "temperature_c": d["temperature"]}
        if d.get("area_acres") is None and request.user.profile.land_area_acres:
            d["area_acres"] = float(request.user.profile.land_area_acres)
        result = call_service(irrigation_service.recommend, **d)
        result["weather_used"] = weather_used
        rec = IrrigationRecommendation.objects.create(
            user=request.user, crop=d["crop"], soil_type=d["soil_type"], growth_stage=d["growth_stage"],
            soil_moisture=d["soil_moisture"], temperature=d["temperature"], rainfall_forecast_mm=d["rainfall_forecast_mm"],
            priority=result["priority"], net_irrigation_mm=result["water_requirement"]["net_irrigation_mm"], result=result)
        return ok({"record_id": rec.id, **result}, status=201)
