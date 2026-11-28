from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAdminUser
from rest_framework.views import APIView

from .responses import ok
from .stats import application_stats, dataset_info, model_info


class AdminStatsAPI(APIView):
    permission_classes = [IsAdminUser]

    @extend_schema(responses=OpenApiTypes.OBJECT, tags=["admin"], summary="Usage analytics, model and dataset information (admin only)")
    def get(self, request):
        stats = application_stats()
        return ok({"stats": stats, "models": model_info(), "datasets": dataset_info()})
