from django.contrib import admin

from .models import FarmerProfile, SoilRecord


@admin.register(FarmerProfile)
class FarmerProfileAdmin(admin.ModelAdmin):
    list_display = ["user", "location_name", "land_area_acres", "soil_type", "updated_at"]
    search_fields = ["user__email", "user__full_name", "location_name"]
    list_filter = ["soil_type"]


@admin.register(SoilRecord)
class SoilRecordAdmin(admin.ModelAdmin):
    list_display = ["label", "user", "nitrogen", "phosphorus", "potassium", "ph", "created_at"]
    search_fields = ["label", "user__email"]
