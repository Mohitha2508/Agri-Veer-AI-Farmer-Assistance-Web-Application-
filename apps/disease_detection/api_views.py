from django.core.files.base import ContentFile
from django.urls import reverse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.views import APIView

from apps.core.api import call_service
from apps.core.responses import ok
from services import disease_service, model_registry

from .models import DiseaseDetection
from .serializers import DiseaseUploadSerializer


class DiseasePredictAPI(APIView):
    parser_classes = [MultiPartParser, FormParser]
    throttle_scope = "ml"

    @extend_schema(responses=OpenApiTypes.OBJECT, request={"multipart/form-data": DiseaseUploadSerializer}, tags=["disease"],
                   summary="Detect plant disease from a leaf image")
    def post(self, request):
        ser = DiseaseUploadSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        img, jpeg = call_service(disease_service.validate_image, ser.validated_data["image"])
        result = call_service(disease_service.predict, img)
        rec = DiseaseDetection(
            user=request.user, crop=result["crop"], predicted_class=result["predicted_class"],
            display_name=result["display_name"], confidence=result["confidence"],
            is_uncertain=result["is_uncertain"], top_predictions=result["top_predictions"],
            model_version=result["model"]["version"],
        )
        rec.image.save("leaf.jpg", ContentFile(jpeg), save=False)
        rec.save()
        return ok({"record_id": rec.id, "image_url": reverse("disease:image", args=[rec.id]), **result}, status=201)


class DiseaseModelInfoAPI(APIView):
    @extend_schema(responses=OpenApiTypes.OBJECT, tags=["disease"], summary="Disease model evaluation metadata")
    def get(self, request):
        meta = call_service(model_registry.read_metadata, "disease_detection")
        keys = ["architecture", "framework", "version", "trained_at", "device", "classes", "input", "dataset",
                "test_metrics", "training", "limitations"]
        return ok({k: meta.get(k) for k in keys})
