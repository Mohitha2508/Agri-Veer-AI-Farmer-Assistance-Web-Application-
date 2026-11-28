from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from apps.farmers.models import SOIL_TYPES
from services import crop_service, model_registry


@login_required
def crop_page(request):
    meta = None
    if crop_service.is_available():
        meta = model_registry.read_metadata("crop_recommendation")
    latest_soil = request.user.soilrecord_records.first()
    return render(request, "crop_recommendation.html", {
        "meta": meta, "soil_types": SOIL_TYPES, "latest_soil": latest_soil,
        "fields": crop_service.FIELDS, "active": "crop",
    })
