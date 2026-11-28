from django.db import models

from apps.core.models import UserRecord


class CropRecommendation(UserRecord):
    nitrogen = models.FloatField()
    phosphorus = models.FloatField()
    potassium = models.FloatField()
    ph = models.FloatField()
    temperature = models.FloatField()
    humidity = models.FloatField()
    rainfall = models.FloatField()
    soil_type = models.CharField(max_length=20, blank=True)

    recommended_crop = models.CharField(max_length=50, db_index=True)
    confidence = models.FloatField(help_text="Model class probability, 0-1")
    alternatives = models.JSONField(default=list)
    explanation = models.JSONField(default=dict)
    model_name = models.CharField(max_length=60)
    model_version = models.CharField(max_length=40, blank=True)

    class Meta(UserRecord.Meta):
        indexes = [models.Index(fields=["user", "-created_at"], name="crop_user_created_idx")]

    def __str__(self):
        return f"{self.recommended_crop} ({self.confidence:.0%})"
