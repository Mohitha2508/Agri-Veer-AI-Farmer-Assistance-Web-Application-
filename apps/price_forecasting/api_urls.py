from django.urls import path

from . import api_views

urlpatterns = [
    path("options/", api_views.PriceOptionsAPI.as_view(), name="api-price-options"),
    path("forecast/", api_views.PriceForecastAPI.as_view(), name="api-price-forecast"),
    path("model/", api_views.PriceModelInfoAPI.as_view(), name="api-price-model"),
]
