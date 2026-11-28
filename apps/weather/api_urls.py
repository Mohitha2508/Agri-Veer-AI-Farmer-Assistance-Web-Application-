from django.urls import path

from . import api_views

urlpatterns = [
    path("forecast/", api_views.WeatherForecastAPI.as_view(), name="api-weather-forecast"),
    path("locations/", api_views.LocationSearchAPI.as_view(), name="api-weather-locations"),
]
