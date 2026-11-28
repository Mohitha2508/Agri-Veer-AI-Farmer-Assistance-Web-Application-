from rest_framework import serializers

from .models import DiseaseDetection


class DiseaseUploadSerializer(serializers.Serializer):
    image = serializers.FileField(help_text="JPEG / PNG / WEBP leaf photo, max 5 MB")


class DiseaseDetectionSerializer(serializers.ModelSerializer):
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = DiseaseDetection
        exclude = ["user", "image"]

    def get_image_url(self, obj) -> str:
        # Images are served only through the owner-checked endpoint, never as public media.
        from django.urls import reverse

        return reverse("disease:image", args=[obj.id])
