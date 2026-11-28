from datetime import timedelta

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .stats import application_stats, dataset_info, model_info


def landing(request):
    return render(request, "landing.html")


@staff_member_required(login_url="accounts:login")
def admin_dashboard(request):
    User = get_user_model()
    q = request.GET.get("q", "").strip()
    farmers = User.objects.filter(is_staff=False).select_related("profile").annotate(
        n_crop=Count("croprecommendation_records", distinct=True),
        n_disease=Count("diseasedetection_records", distinct=True),
        n_price=Count("priceforecast_records", distinct=True),
    ).order_by("-date_joined")
    if q:
        farmers = farmers.filter(Q(email__icontains=q) | Q(full_name__icontains=q) | Q(profile__location_name__icontains=q))
    page = Paginator(farmers, 10).get_page(request.GET.get("page"))
    return render(request, "admin_dashboard.html", {
        "stats": application_stats(), "models": model_info(), "datasets": dataset_info(), "page": page, "q": q,
        "active": "admin",
    })


@staff_member_required(login_url="accounts:login")
@require_POST
def toggle_farmer_active(request, pk):
    User = get_user_model()
    user = get_object_or_404(User, pk=pk, is_staff=False)
    user.is_active = not user.is_active
    user.save(update_fields=["is_active"])
    messages.info(request, f"{user.email} is now {'active' if user.is_active else 'deactivated'}.")
    return redirect("core:admin_dashboard")


def recent_window():
    return timezone.now() - timedelta(days=30)
