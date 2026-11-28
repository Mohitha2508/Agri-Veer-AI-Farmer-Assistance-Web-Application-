from django.db import models

from apps.core.models import UserRecord


class SavedReport(UserRecord):
    title = models.CharField(max_length=150)
    file = models.FileField(upload_to="reports/")
    includes = models.JSONField(default=dict, help_text="IDs of the saved records used in the report")
    notes = models.TextField(blank=True)

    class Meta(UserRecord.Meta):
        indexes = [models.Index(fields=["user", "-created_at"], name="report_user_created_idx")]

    def __str__(self):
        return self.title
