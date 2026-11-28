from django.contrib.auth.decorators import login_required
from django.shortcuts import render


@login_required
def weather_page(request):
    return render(request, "weather.html", {"profile": request.user.profile, "active": "weather"})
