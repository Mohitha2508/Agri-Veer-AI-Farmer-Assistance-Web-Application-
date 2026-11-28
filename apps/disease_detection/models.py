import uuid

from django.db import models

from apps.core.models import UserRecord


def leaf_upload_path(instance, filename):
    # Never trust the client file name: store under a random name.
    return f"leaf_images/{instance.user_id}/{uuid.uuid4().hex}.jpg"


class DiseaseDetection(UserRecord):
    image = models.ImageField(upload_to=leaf_upload_path)
    crop = models.CharField(max_length=40, blank=True)
    predicted_class = models.CharField(max_length=80, db_index=True)
    display_name = models.CharField(max_length=120)
    confidence = models.FloatField()
    is_uncertain = models.BooleanField(default=False)
    top_predictions = models.JSONField(default=list)
    model_version = models.CharField(max_length=40, blank=True)

    class Meta(UserRecord.Meta):
        indexes = [models.Index(fields=["user", "-created_at"], name="disease_user_created_idx")]

    def __str__(self):
        return f"{self.display_name} ({self.confidence:.0%})"
