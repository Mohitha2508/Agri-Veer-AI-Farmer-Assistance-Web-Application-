from django.urls import path

from . import api_views

urlpatterns = [
    path("predict/", api_views.DiseasePredictAPI.as_view(), name="api-disease-predict"),
    path("model/", api_views.DiseaseModelInfoAPI.as_view(), name="api-disease-model"),
]
