from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from services import irrigation_service


@login_required
def irrigation_page(request):
    return render(request, "irrigation.html", {
        "crops": irrigation_service.crop_choices(), "soils": irrigation_service.soil_choices(),
        "stages": irrigation_service.stage_choices(), "profile": request.user.profile, "active": "irrigation",
    })
