from django.urls import path
from rest_framework.routers import DefaultRouter

from . import api_views

router = DefaultRouter()
router.register("soil-records", api_views.SoilRecordViewSet, basename="soil-record")

urlpatterns = [
    path("profile/", api_views.ProfileAPI.as_view(), name="api-farmer-profile"),
    path("dashboard/", api_views.DashboardAPI.as_view(), name="api-farmer-dashboard"),
    path("history/", api_views.HistoryAPI.as_view(), name="api-farmer-history"),
    path("history/<str:rtype>/<int:pk>/", api_views.HistoryDetailAPI.as_view(), name="api-farmer-history-detail"),
] + router.urls
