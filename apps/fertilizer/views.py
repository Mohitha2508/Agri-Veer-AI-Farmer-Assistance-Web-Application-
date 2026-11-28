from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from apps.farmers.models import SOIL_TYPES
from services import fertilizer_service


@login_required
def fertilizer_page(request):
    r = fertilizer_service.rules()
    return render(request, "fertilizer.html", {
        "crops": fertilizer_service.crop_choices(), "stages": fertilizer_service.stage_choices(),
        "soil_types": [s for s in SOIL_TYPES if s[0]], "ratings": r["soil_ratings"], "active": "fertilizer",
        "latest_soil": request.user.soilrecord_records.first(), "profile": request.user.profile,
    })
