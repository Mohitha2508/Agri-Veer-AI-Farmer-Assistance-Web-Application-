from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularRedocView, SpectacularSwaggerView

admin.site.site_header = "Agri Veer Administration"
admin.site.site_title = "Agri Veer Admin"

api_patterns = [
    path("auth/", include("apps.accounts.api_urls")),
    path("farmer/", include("apps.farmers.api_urls")),
    path("crop/", include("apps.crop_recommendation.api_urls")),
    path("disease/", include("apps.disease_detection.api_urls")),
    path("price/", include("apps.price_forecasting.api_urls")),
    path("fertilizer/", include("apps.fertilizer.api_urls")),
    path("weather/", include("apps.weather.api_urls")),
    path("irrigation/", include("apps.irrigation.api_urls")),
    path("assistant/", include("apps.assistant.api_urls")),
    path("reports/", include("apps.reports.api_urls")),
    path("admin/", include("apps.core.api_urls")),
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
]

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include(api_patterns)),
    path("accounts/", include("apps.accounts.urls")),
    path("", include("apps.core.urls")),
    path("", include("apps.farmers.urls")),
    path("crop/", include("apps.crop_recommendation.urls")),
    path("disease/", include("apps.disease_detection.urls")),
    path("price/", include("apps.price_forecasting.urls")),
    path("fertilizer/", include("apps.fertilizer.urls")),
    path("weather/", include("apps.weather.urls")),
    path("irrigation/", include("apps.irrigation.urls")),
    path("assistant/", include("apps.assistant.urls")),
    path("reports/", include("apps.reports.urls")),
]

# Note: MEDIA files (leaf photos, PDF reports) are intentionally NOT served publicly.
# They are streamed only through owner-checked views (disease:image, reports:download).
