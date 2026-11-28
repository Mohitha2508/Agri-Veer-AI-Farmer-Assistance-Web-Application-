from django.contrib import admin

from .models import PriceForecast


@admin.register(PriceForecast)
class PriceForecastAdmin(admin.ModelAdmin):
    list_display = ["id", "user", "commodity", "market", "horizon_weeks", "predicted_price", "trend", "created_at"]
    list_filter = ["commodity", "trend"]
    search_fields = ["user__email", "commodity", "market"]
