from django.urls import path

from . import api_views

urlpatterns = [
    path("options/", api_views.IrrigationOptionsAPI.as_view(), name="api-irrigation-options"),
    path("recommend/", api_views.IrrigationRecommendAPI.as_view(), name="api-irrigation-recommend"),
]
