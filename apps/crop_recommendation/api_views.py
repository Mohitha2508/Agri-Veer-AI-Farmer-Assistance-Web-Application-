from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from apps.core.api import call_service
from apps.core.responses import ok
from services import crop_service, model_registry

from .models import CropRecommendation
from .serializers import CropInputSerializer


class CropRecommendAPI(APIView):
    throttle_scope = "ml"

    @extend_schema(responses=OpenApiTypes.OBJECT, request=CropInputSerializer, tags=["crop"], summary="Recommend a crop from soil and climate data")
    def post(self, request):
        ser = CropInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        result = call_service(crop_service.recommend, ser.validated_data)
        v = result["inputs"]
        rec = CropRecommendation.objects.create(
            user=request.user, nitrogen=v["nitrogen"], phosphorus=v["phosphorus"], potassium=v["potassium"],
            ph=v["ph"], temperature=v["temperature"], humidity=v["humidity"], rainfall=v["rainfall"],
            soil_type=v.get("soil_type", ""), recommended_crop=result["recommended_crop"],
            confidence=result["confidence"], alternatives=result["alternatives"], explanation=result["explanation"],
            model_name=result["model"]["name"], model_version=result["model"]["version"],
        )
        return ok({"record_id": rec.id, **result}, status=201)


class CropModelInfoAPI(APIView):
    @extend_schema(responses=OpenApiTypes.OBJECT, tags=["crop"], summary="Crop model evaluation metadata")
    def get(self, request):
        meta = call_service(model_registry.read_metadata, "crop_recommendation")
        keys = ["model_name", "version", "trained_at", "selection_metric", "cv_results", "test_metrics",
                "test_results_all_models", "feature_importances", "classes", "dataset", "feature_ranges", "notes"]
        return ok({k: meta.get(k) for k in keys})
