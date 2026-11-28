from django.urls import path

from . import api_views

urlpatterns = [path("stats/", api_views.AdminStatsAPI.as_view(), name="api-admin-stats")]
