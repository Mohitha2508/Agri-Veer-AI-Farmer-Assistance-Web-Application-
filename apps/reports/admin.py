from django.contrib import admin

from .models import SavedReport


@admin.register(SavedReport)
class SavedReportAdmin(admin.ModelAdmin):
    list_display = ["id", "user", "title", "created_at"]
    search_fields = ["user__email", "title"]
