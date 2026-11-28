from django.contrib import admin

from .models import WeatherRecord


@admin.register(WeatherRecord)
class WeatherRecordAdmin(admin.ModelAdmin):
    list_display = ["id", "user", "location_name", "latitude", "longitude", "fetched_at"]
    search_fields = ["user__email", "location_name"]
