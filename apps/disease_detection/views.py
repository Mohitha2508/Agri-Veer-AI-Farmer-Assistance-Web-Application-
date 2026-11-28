from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, render

from services import disease_service, model_registry

from .models import DiseaseDetection


@login_required
def disease_page(request):
    meta = model_registry.read_metadata("disease_detection") if disease_service.is_available() else None
    kb = disease_service.knowledge()
    classes = [kb.get(c, {}).get("display_name", c) for c in (meta or {}).get("classes", [])]
    return render(request, "disease_detection.html", {
        "meta": meta, "classes": classes, "max_mb": settings.DISEASE_MAX_UPLOAD_MB, "active": "disease",
        "disclaimer": kb["_meta"]["disclaimer"],
        "recent": DiseaseDetection.objects.filter(user=request.user)[:4],
    })


@login_required
def disease_image(request, pk):
    """Serve a leaf image only to the farmer who uploaded it (or staff)."""
    qs = DiseaseDetection.objects.all() if request.user.is_staff else DiseaseDetection.objects.filter(user=request.user)
    rec = get_object_or_404(qs, pk=pk)
    try:
        return FileResponse(rec.image.open("rb"), content_type="image/jpeg")
    except FileNotFoundError:
        raise Http404("Image file missing")
