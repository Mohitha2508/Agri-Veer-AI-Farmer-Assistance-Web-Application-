from django.utils.dateparse import parse_datetime
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.views import APIView

from apps.core.api import InvalidInput, call_service
from apps.core.responses import ok
from services import weather_service

from .models import WeatherRecord


class WeatherForecastAPI(APIView):
    throttle_scope = "weather"

    @extend_schema(responses=OpenApiTypes.OBJECT, tags=["weather"], summary="Live Open-Meteo forecast with farming alerts", parameters=[
        OpenApiParameter("lat", float, required=False), OpenApiParameter("lon", float, required=False),
        OpenApiParameter("location_name", str, required=False),
        OpenApiParameter("save", bool, required=False, description="Store this snapshot in the farmer's history")])
    def get(self, request):
        lat, lon = request.query_params.get("lat"), request.query_params.get("lon")
        name = request.query_params.get("location_name", "")[:150]
        profile = request.user.profile
        if lat in (None, "") or lon in (None, ""):
            if not profile.has_coordinates:
                raise InvalidInput("Provide lat and lon, or save your farm coordinates in your profile.")
            lat, lon, name = profile.latitude, profile.longitude, name or profile.location_name
        data = call_service(weather_service.get_forecast, lat, lon)
        record_id = None
        if request.query_params.get("save") in ("1", "true", "True"):
            rec = WeatherRecord.objects.create(user=request.user, latitude=data["latitude"], longitude=data["longitude"],
                                               location_name=name, current=data["current"], daily=data["daily"],
                                               alerts=data["alerts"], fetched_at=parse_datetime(data["fetched_at"]))
            record_id = rec.id
        return ok({"record_id": record_id, "location_name": name, **data})


class LocationSearchAPI(APIView):
    throttle_scope = "weather"

    @extend_schema(responses=OpenApiTypes.OBJECT, tags=["weather"], summary="Search a place name (Open-Meteo geocoding)",
                   parameters=[OpenApiParameter("q", str, required=True)])
    def get(self, request):
        return ok(call_service(weather_service.search_locations, request.query_params.get("q", "")))
