from django.contrib import admin

from .models import ChatMessage


@admin.register(ChatMessage)
class ChatMessageAdmin(admin.ModelAdmin):
    list_display = ["id", "user", "role", "grounded", "confidence", "created_at"]
    list_filter = ["role", "grounded"]
    search_fields = ["user__email", "content"]
