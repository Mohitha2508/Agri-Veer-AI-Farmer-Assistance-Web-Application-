from django.contrib import admin

from .models import IrrigationRecommendation


@admin.register(IrrigationRecommendation)
class IrrigationRecommendationAdmin(admin.ModelAdmin):
    list_display = ["id", "user", "crop", "soil_type", "growth_stage", "priority", "net_irrigation_mm", "created_at"]
    list_filter = ["crop", "priority"]
    search_fields = ["user__email", "crop"]
