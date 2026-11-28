from django.contrib import admin

from .models import DiseaseDetection


@admin.register(DiseaseDetection)
class DiseaseDetectionAdmin(admin.ModelAdmin):
    list_display = ["id", "user", "display_name", "confidence", "is_uncertain", "created_at"]
    list_filter = ["predicted_class", "is_uncertain"]
    search_fields = ["user__email", "display_name"]
