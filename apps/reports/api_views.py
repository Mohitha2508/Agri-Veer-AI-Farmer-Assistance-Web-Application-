from django.http import FileResponse, Http404
from drf_spectacular.utils import extend_schema
from rest_framework import generics
from rest_framework.views import APIView

from apps.core.permissions import IsOwner
from apps.core.responses import ok

from .builder import create_report
from .models import SavedReport
from .serializers import ReportCreateSerializer, SavedReportSerializer


class ReportListCreateAPI(generics.ListAPIView):
    serializer_class = SavedReportSerializer
    search_fields = ["title", "notes"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return SavedReport.objects.none()
        return SavedReport.objects.filter(user=self.request.user).order_by("-created_at")

    @extend_schema(request=ReportCreateSerializer, responses=SavedReportSerializer, tags=["reports"],
                   summary="Generate a PDF report from saved records")
    def post(self, request):
        ser = ReportCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        rep = create_report(request.user, **ser.validated_data)
        return ok(SavedReportSerializer(rep).data, status=201)


class ReportDetailAPI(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = SavedReportSerializer
    permission_classes = generics.RetrieveUpdateDestroyAPIView.permission_classes + [IsOwner]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return SavedReport.objects.none()
        return SavedReport.objects.filter(user=self.request.user)

    def retrieve(self, request, *args, **kwargs):
        return ok(super().retrieve(request, *args, **kwargs).data)

    def update(self, request, *args, **kwargs):
        return ok(super().update(request, *args, **kwargs).data)

    def perform_destroy(self, instance):
        instance.file.delete(save=False)
        instance.delete()

    def destroy(self, request, *args, **kwargs):
        super().destroy(request, *args, **kwargs)
        return ok({"deleted": True})


class ReportDownloadAPI(APIView):
    @extend_schema(tags=["reports"], summary="Download the PDF (owner only)", responses={(200, "application/pdf"): bytes})
    def get(self, request, pk):
        rep = SavedReport.objects.filter(pk=pk, user=request.user).first()
        if rep is None:
            raise Http404
        return FileResponse(rep.file.open("rb"), as_attachment=True, filename=f"agri-veer-report-{rep.id}.pdf",
                            content_type="application/pdf")
