from django.urls import path

from . import api_views

urlpatterns = [
    path("recommend/", api_views.CropRecommendAPI.as_view(), name="api-crop-recommend"),
    path("model/", api_views.CropModelInfoAPI.as_view(), name="api-crop-model"),
]
