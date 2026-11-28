from django.db import models

from apps.core.models import UserRecord


class IrrigationRecommendation(UserRecord):
    crop = models.CharField(max_length=40, db_index=True)
    soil_type = models.CharField(max_length=20)
    growth_stage = models.CharField(max_length=30)
    soil_moisture = models.FloatField(help_text="Volumetric soil moisture, %")
    temperature = models.FloatField()
    rainfall_forecast_mm = models.FloatField()
    priority = models.CharField(max_length=10)
    net_irrigation_mm = models.FloatField()
    result = models.JSONField(default=dict)

    class Meta(UserRecord.Meta):
        indexes = [models.Index(fields=["user", "-created_at"], name="irrig_user_created_idx")]

    def __str__(self):
        return f"Irrigation {self.crop}: {self.priority}"
