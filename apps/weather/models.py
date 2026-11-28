from django.db import models

from apps.core.models import UserRecord


class WeatherRecord(UserRecord):
    """Snapshot of a live Open-Meteo response that the farmer looked up."""

    latitude = models.FloatField()
    longitude = models.FloatField()
    location_name = models.CharField(max_length=150, blank=True)
    current = models.JSONField(default=dict)
    daily = models.JSONField(default=list)
    alerts = models.JSONField(default=list)
    fetched_at = models.DateTimeField()

    class Meta(UserRecord.Meta):
        indexes = [models.Index(fields=["user", "-created_at"], name="weather_user_created_idx")]

    def __str__(self):
        return f"Weather {self.location_name or (self.latitude, self.longitude)}"
