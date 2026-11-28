from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from apps.core.api import call_service
from apps.core.responses import ok
from apps.farmers.models import SOIL_TYPES
from services import fertilizer_service

from .models import FertilizerRecommendation
from .serializers import FertilizerInputSerializer


class FertilizerOptionsAPI(APIView):
    @extend_schema(responses=OpenApiTypes.OBJECT, tags=["fertilizer"], summary="Supported crops, growth stages and soil ratings")
    def get(self, request):
        r = fertilizer_service.rules()
        return ok({"crops": dict(fertilizer_service.crop_choices()), "growth_stages": dict(fertilizer_service.stage_choices()),
                   "soil_types": {k: v for k, v in SOIL_TYPES if k}, "soil_ratings": r["soil_ratings"]})


class FertilizerRecommendAPI(APIView):
    @extend_schema(responses=OpenApiTypes.OBJECT, request=FertilizerInputSerializer, tags=["fertilizer"], summary="Rule-based fertilizer advice")
    def post(self, request):
        ser = FertilizerInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        result = call_service(fertilizer_service.recommend, **d)
        rec = FertilizerRecommendation.objects.create(user=request.user, crop=result["crop"], growth_stage=d["growth_stage"],
                                                      soil_type=d.get("soil_type", ""), nitrogen=d["nitrogen"],
                                                      phosphorus=d["phosphorus"], potassium=d["potassium"], ph=d["ph"],
                                                      result=result)
        return ok({"record_id": rec.id, **result}, status=201)
