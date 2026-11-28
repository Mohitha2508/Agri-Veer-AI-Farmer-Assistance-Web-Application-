from django.http import Http404
from django.utils.dateparse import parse_date
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import viewsets
from rest_framework.views import APIView

from apps.core.api import InvalidInput
from apps.core.pagination import StandardPagination
from apps.core.permissions import IsOwner
from apps.core.responses import ok

from . import history
from .models import SoilRecord
from .serializers import FarmerProfileSerializer, SoilRecordSerializer


class ProfileAPI(APIView):
    @extend_schema(responses=FarmerProfileSerializer, tags=["farmer"], summary="Get the farmer profile")
    def get(self, request):
        return ok(FarmerProfileSerializer(request.user.profile).data)

    @extend_schema(request=FarmerProfileSerializer, responses=FarmerProfileSerializer, tags=["farmer"])
    def put(self, request):
        return self._update(request, partial=False)

    @extend_schema(request=FarmerProfileSerializer, responses=FarmerProfileSerializer, tags=["farmer"])
    def patch(self, request):
        return self._update(request, partial=True)

    def _update(self, request, partial):
        ser = FarmerProfileSerializer(request.user.profile, data=request.data, partial=partial)
        ser.is_valid(raise_exception=True)
        ser.save()
        return ok(ser.data)


def _dates(params):
    out = []
    for k in ("date_from", "date_to"):
        v = params.get(k)
        if v:
            d = parse_date(v)
            if d is None:
                raise InvalidInput(f"{k} must be YYYY-MM-DD.")
            out.append(d)
        else:
            out.append(None)
    return out


class HistoryAPI(APIView):
    @extend_schema(responses=OpenApiTypes.OBJECT, tags=["farmer"], summary="Farming history (search, filter, paginate)", parameters=[
        OpenApiParameter("type", str, enum=list(history.TYPES)), OpenApiParameter("q", str),
        OpenApiParameter("date_from", str), OpenApiParameter("date_to", str), OpenApiParameter("page", int)])
    def get(self, request):
        t = request.query_params.get("type")
        if t and t not in history.TYPES:
            raise InvalidInput(f"type must be one of: {', '.join(history.TYPES)}")
        date_from, date_to = _dates(request.query_params)
        items = history.combined(request.user, [t] if t else None, request.query_params.get("q", "").strip(),
                                 date_from, date_to)
        paginator = StandardPagination()
        page = paginator.paginate_queryset(items, request, view=self)
        for i in page:
            i["created_at"] = i["created_at"].isoformat()
        return paginator.get_paginated_response(page)


class HistoryDetailAPI(APIView):
    """Read or delete a single private history record. Other farmers' records return 404."""

    def _get(self, request, rtype, pk):
        if rtype not in history.TYPES:
            raise Http404
        t = history.TYPES[rtype]
        try:
            return t, t.model.objects.get(pk=pk, user=request.user)
        except t.model.DoesNotExist:
            raise Http404

    @extend_schema(responses=OpenApiTypes.OBJECT, tags=["farmer"], summary="Get one history record",
                   operation_id="farmer_history_detail_retrieve")
    def get(self, request, rtype, pk):
        t, obj = self._get(request, rtype, pk)
        return ok({"type": rtype, **t.serializer(obj).data})

    @extend_schema(responses=OpenApiTypes.OBJECT, tags=["farmer"], summary="Delete one history record")
    def delete(self, request, rtype, pk):
        t, obj = self._get(request, rtype, pk)
        if hasattr(obj, "image") and obj.image:
            obj.image.delete(save=False)
        if hasattr(obj, "file") and obj.file:
            obj.file.delete(save=False)
        obj.delete()
        return ok({"deleted": True, "type": rtype, "id": pk})


class DashboardAPI(APIView):
    @extend_schema(responses=OpenApiTypes.OBJECT, tags=["farmer"], summary="Dashboard summary counts and recent activity")
    def get(self, request):
        recent = history.combined(request.user, per_type_limit=8)[:8]
        for i in recent:
            i["created_at"] = i["created_at"].isoformat()
        return ok({"counts": history.counts(request.user), "recent": recent,
                   "profile_completeness": request.user.profile.completeness})


class SoilRecordViewSet(viewsets.ModelViewSet):
    """CRUD for the farmer's soil test records with search, filtering and pagination."""

    serializer_class = SoilRecordSerializer
    permission_classes = viewsets.ModelViewSet.permission_classes + [IsOwner]
    search_fields = ["label", "notes"]
    filterset_fields = ["soil_type"]
    ordering_fields = ["created_at", "tested_on", "ph"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return SoilRecord.objects.none()
        return SoilRecord.objects.filter(user=self.request.user).order_by("-created_at")

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)

    def retrieve(self, request, *args, **kwargs):
        return ok(super().retrieve(request, *args, **kwargs).data)

    def create(self, request, *args, **kwargs):
        return ok(super().create(request, *args, **kwargs).data, status=201)

    def update(self, request, *args, **kwargs):
        return ok(super().update(request, *args, **kwargs).data)

    def destroy(self, request, *args, **kwargs):
        super().destroy(request, *args, **kwargs)
        return ok({"deleted": True})
