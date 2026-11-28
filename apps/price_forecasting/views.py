from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from services import model_registry, price_service


@login_required
def price_page(request):
    meta = model_registry.read_metadata("price_forecasting") if price_service.is_available() else None
    return render(request, "price_forecasting.html", {"meta": meta, "active": "price"})
