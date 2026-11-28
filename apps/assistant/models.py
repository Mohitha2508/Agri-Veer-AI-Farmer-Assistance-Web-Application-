from django.db import models

from apps.core.models import UserRecord


class ChatMessage(UserRecord):
    ROLE_CHOICES = [("user", "Farmer"), ("assistant", "Assistant")]

    role = models.CharField(max_length=10, choices=ROLE_CHOICES)
    content = models.TextField()
    grounded = models.BooleanField(default=True)
    confidence = models.FloatField(null=True, blank=True)
    sources = models.JSONField(default=list)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [models.Index(fields=["user", "created_at"], name="chat_user_created_idx")]

    def __str__(self):
        return f"{self.role}: {self.content[:40]}"
