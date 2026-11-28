from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST

from apps.crop_recommendation.models import CropRecommendation
from apps.disease_detection.models import DiseaseDetection
from apps.irrigation.models import IrrigationRecommendation
from apps.price_forecasting.models import PriceForecast

from . import history
from .forms import ProfileForm, SoilRecordForm
from .models import SoilRecord


def _insights(user) -> list[dict]:
    tips = []
    prof = user.profile
    if not prof.has_coordinates:
        tips.append({"icon": "bi-geo-alt", "text": "Add your farm coordinates in your profile to get local weather alerts and weather-aware irrigation advice.", "link": "farmers:profile"})
    crop = CropRecommendation.objects.filter(user=user).first()
    if crop:
        tips.append({"icon": "bi-flower1", "text": f"Your latest soil analysis suits {crop.recommended_crop.title()} ({crop.confidence:.0%} model probability).", "link": "crop:page"})
    else:
        tips.append({"icon": "bi-flower1", "text": "Run a crop recommendation with your soil test values to find suitable crops.", "link": "crop:page"})
    dis = DiseaseDetection.objects.filter(user=user).first()
    if dis and not dis.predicted_class.endswith("healthy"):
        tips.append({"icon": "bi-bug", "text": f"Last leaf scan suggested {dis.display_name}. Monitor the field and confirm with an expert.", "link": "disease:page"})
    irr = IrrigationRecommendation.objects.filter(user=user).first()
    if irr and irr.priority == "high":
        tips.append({"icon": "bi-moisture", "text": f"Your last irrigation check for {irr.crop.title()} was HIGH priority.", "link": "irrigation:page"})
    price = PriceForecast.objects.filter(user=user).first()
    if price:
        tips.append({"icon": "bi-graph-up-arrow", "text": f"{price.commodity} at {price.market} was forecast as {price.trend} ({price.trend_pct:+.1f}%).", "link": "price:page"})
    return tips[:5]


@login_required
def dashboard(request):
    counts = history.counts(request.user)
    return render(request, "dashboard.html", {
        "counts": counts, "recent": history.combined(request.user, per_type_limit=6)[:8],
        "insights": _insights(request.user), "profile": request.user.profile, "active": "dashboard",
    })


@login_required
def profile_view(request):
    prof = request.user.profile
    form = ProfileForm(request.POST or None, instance=prof)
    soil_form = SoilRecordForm()
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Profile updated.")
        return redirect("farmers:profile")
    return render(request, "profile.html", {
        "form": form, "soil_form": soil_form, "soil_records": SoilRecord.objects.filter(user=request.user)[:20],
        "active": "profile",
    })


@login_required
@require_POST
def soil_create(request):
    form = SoilRecordForm(request.POST)
    if form.is_valid():
        rec = form.save(commit=False)
        rec.user = request.user
        rec.save()
        messages.success(request, f"Soil record '{rec.label}' saved.")
    else:
        messages.error(request, "Could not save soil record: " + "; ".join(f"{k}: {', '.join(v)}" for k, v in form.errors.items()))
    return redirect("farmers:profile")


@login_required
@require_POST
def soil_delete(request, pk):
    rec = get_object_or_404(SoilRecord, pk=pk, user=request.user)
    rec.delete()
    messages.info(request, "Soil record deleted.")
    return redirect("farmers:profile")


@login_required
def history_view(request):
    t = request.GET.get("type") or None
    if t and t not in history.TYPES:
        t = None
    q = request.GET.get("q", "").strip()
    date_from, date_to = parse_date(request.GET.get("date_from") or ""), parse_date(request.GET.get("date_to") or "")
    items = history.combined(request.user, [t] if t else None, q, date_from, date_to)
    page = history.paginate(items, request.GET.get("page"), 10)
    params = request.GET.copy()
    params.pop("page", None)
    return render(request, "history.html", {
        "page": page, "types": history.TYPES, "selected_type": t, "q": q,
        "date_from": request.GET.get("date_from", ""), "date_to": request.GET.get("date_to", ""),
        "querystring": params.urlencode(), "counts": history.counts(request.user), "active": "history",
    })


@login_required
def history_detail(request, rtype, pk):
    if rtype not in history.TYPES:
        from django.http import Http404

        raise Http404
    t = history.TYPES[rtype]
    obj = get_object_or_404(t.model, pk=pk, user=request.user)
    return render(request, "history_detail.html", {"t": t, "obj": obj, "rtype": rtype, "active": "history",
                                                   "data": t.serializer(obj).data})


@login_required
@require_POST
def history_delete(request, rtype, pk):
    if rtype not in history.TYPES:
        from django.http import Http404

        raise Http404
    t = history.TYPES[rtype]
    obj = get_object_or_404(t.model, pk=pk, user=request.user)
    for field in ("image", "file"):
        f = getattr(obj, field, None)
        if f:
            f.delete(save=False)
    obj.delete()
    messages.info(request, f"{t.label} deleted.")
    return redirect("farmers:history")
