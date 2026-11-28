from django.db import models

from apps.core.models import UserRecord


class PriceForecast(UserRecord):
    commodity = models.CharField(max_length=60, db_index=True)
    market = models.CharField(max_length=80)
    horizon_weeks = models.PositiveSmallIntegerField()
    last_actual_date = models.DateField()
    last_actual_price = models.FloatField()
    predicted_price = models.FloatField(help_text="Forecast at the end of the horizon (Rs/quintal)")
    trend = models.CharField(max_length=20)
    trend_pct = models.FloatField()
    forecast = models.JSONField(default=list, help_text="[{date, price, lower, upper}] - predicted")
    history = models.JSONField(default=list, help_text="[{date, price}] - actual weekly modal prices")
    model_name = models.CharField(max_length=60)
    metrics = models.JSONField(default=dict)

    class Meta(UserRecord.Meta):
        indexes = [models.Index(fields=["user", "-created_at"], name="price_user_created_idx")]

    def __str__(self):
        return f"{self.commodity} @ {self.market}: {self.predicted_price:.0f}"
