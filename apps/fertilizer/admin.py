from django.contrib import admin

from .models import FertilizerRecommendation


@admin.register(FertilizerRecommendation)
class FertilizerRecommendationAdmin(admin.ModelAdmin):
    list_display = ["id", "user", "crop", "growth_stage", "soil_type", "created_at"]
    list_filter = ["crop", "growth_stage"]
    search_fields = ["user__email", "crop"]
