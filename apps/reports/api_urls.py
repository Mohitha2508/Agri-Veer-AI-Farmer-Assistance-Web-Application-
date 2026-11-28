from django.urls import path

from . import api_views

urlpatterns = [
    path("", api_views.ReportListCreateAPI.as_view(), name="api-reports"),
    path("<int:pk>/", api_views.ReportDetailAPI.as_view(), name="api-report-detail"),
    path("<int:pk>/download/", api_views.ReportDownloadAPI.as_view(), name="api-report-download"),
]
