from django.urls import path

from . import api_views

urlpatterns = [
    path("options/", api_views.FertilizerOptionsAPI.as_view(), name="api-fertilizer-options"),
    path("recommend/", api_views.FertilizerRecommendAPI.as_view(), name="api-fertilizer-recommend"),
]
