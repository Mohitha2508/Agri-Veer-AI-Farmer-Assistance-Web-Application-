from django.db import models

from apps.core.models import UserRecord


class FertilizerRecommendation(UserRecord):
    crop = models.CharField(max_length=40, db_index=True)
    growth_stage = models.CharField(max_length=30)
    soil_type = models.CharField(max_length=20, blank=True)
    nitrogen = models.FloatField(help_text="Available N, kg/ha")
    phosphorus = models.FloatField(help_text="Available P, kg/ha")
    potassium = models.FloatField(help_text="Available K, kg/ha")
    ph = models.FloatField()
    result = models.JSONField(default=dict)

    class Meta(UserRecord.Meta):
        indexes = [models.Index(fields=["user", "-created_at"], name="fert_user_created_idx")]

    def __str__(self):
        return f"Fertilizer advice for {self.crop}"
