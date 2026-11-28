from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.core.models import UserRecord

SOIL_TYPES = [
    ("", "Not specified"),
    ("alluvial", "Alluvial"),
    ("black", "Black (Regur)"),
    ("red", "Red"),
    ("laterite", "Laterite"),
    ("sandy", "Sandy"),
    ("loamy", "Loamy"),
    ("clay", "Clay"),
    ("silty", "Silty"),
]


class FarmerProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    phone = models.CharField(max_length=20, blank=True)
    location_name = models.CharField(max_length=120, blank=True)
    latitude = models.FloatField(
        null=True, blank=True, validators=[MinValueValidator(-90), MaxValueValidator(90)]
    )
    longitude = models.FloatField(
        null=True, blank=True, validators=[MinValueValidator(-180), MaxValueValidator(180)]
    )
    land_area_acres = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)]
    )
    preferred_crops = models.CharField(max_length=255, blank=True, help_text="Comma-separated crop names")
    soil_type = models.CharField(max_length=20, choices=SOIL_TYPES, blank=True)
    soil_notes = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Profile of {self.user.email}"

    @property
    def preferred_crop_list(self):
        return [c.strip() for c in self.preferred_crops.split(",") if c.strip()]

    @property
    def has_coordinates(self):
        return self.latitude is not None and self.longitude is not None

    @property
    def completeness(self) -> int:
        fields = [self.location_name, self.has_coordinates or None, self.land_area_acres, self.preferred_crops, self.soil_type]
        return int(round(100 * sum(1 for f in fields if f) / len(fields)))


class SoilRecord(UserRecord):
    """A soil test result saved by the farmer (e.g. from a Soil Health Card)."""

    label = models.CharField(max_length=100, help_text="Field / plot name")
    nitrogen = models.FloatField(validators=[MinValueValidator(0), MaxValueValidator(2000)])
    phosphorus = models.FloatField(validators=[MinValueValidator(0), MaxValueValidator(500)])
    potassium = models.FloatField(validators=[MinValueValidator(0), MaxValueValidator(2000)])
    ph = models.FloatField(validators=[MinValueValidator(0), MaxValueValidator(14)])
    organic_carbon = models.FloatField(
        null=True, blank=True, validators=[MinValueValidator(0), MaxValueValidator(10)], help_text="%"
    )
    soil_type = models.CharField(max_length=20, choices=SOIL_TYPES, blank=True)
    tested_on = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta(UserRecord.Meta):
        indexes = [models.Index(fields=["user", "-created_at"], name="soil_user_created_idx")]

    def __str__(self):
        return f"{self.label} ({self.user_id})"
