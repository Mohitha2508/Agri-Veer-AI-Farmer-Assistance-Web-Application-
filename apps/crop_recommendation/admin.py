from django.contrib import admin

from .models import CropRecommendation


@admin.register(CropRecommendation)
class CropRecommendationAdmin(admin.ModelAdmin):
    list_display = ["id", "user", "recommended_crop", "confidence", "model_name", "created_at"]
    list_filter = ["recommended_crop", "model_name"]
    search_fields = ["user__email", "recommended_crop"]
    readonly_fields = ["created_at"]
