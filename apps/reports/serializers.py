from django.urls import reverse
from rest_framework import serializers

from .models import SavedReport


class ReportCreateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=150, required=False, allow_blank=True)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    use_latest = serializers.BooleanField(default=True, help_text="Use the latest saved record of each type when no id is given")
    crop_id = serializers.IntegerField(required=False, allow_null=True)
    disease_id = serializers.IntegerField(required=False, allow_null=True)
    price_id = serializers.IntegerField(required=False, allow_null=True)
    fertilizer_id = serializers.IntegerField(required=False, allow_null=True)
    irrigation_id = serializers.IntegerField(required=False, allow_null=True)
    weather_id = serializers.IntegerField(required=False, allow_null=True)


class SavedReportSerializer(serializers.ModelSerializer):
    download_url = serializers.SerializerMethodField()

    class Meta:
        model = SavedReport
        fields = ["id", "title", "notes", "includes", "created_at", "download_url"]
        read_only_fields = ["id", "includes", "created_at", "download_url"]

    def get_download_url(self, obj) -> str:
        return reverse("reports:download", args=[obj.id])
