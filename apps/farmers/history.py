"""Registry of the per-farmer history record types used by history/dashboard/reports."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from django.core.paginator import Paginator
from django.db.models import Q


@dataclass
class HistoryType:
    key: str
    label: str
    icon: str
    model_path: str
    serializer_path: str
    search_fields: list
    title: Callable
    summary: Callable

    @property
    def model(self):
        from django.apps import apps

        app_label, name = self.model_path.split(".")
        return apps.get_model(app_label, name)

    @property
    def serializer(self):
        import importlib

        module, _, cls = self.serializer_path.rpartition(".")
        return getattr(importlib.import_module(module), cls)


def _pct(x):
    return f"{x:.0%}"


TYPES = {
    "crop": HistoryType("crop", "Crop recommendation", "bi-flower1", "crop_recommendation.CropRecommendation",
                        "apps.crop_recommendation.serializers.CropRecommendationSerializer", ["recommended_crop"],
                        lambda o: f"Recommended {o.recommended_crop.title()}",
                        lambda o: f"{_pct(o.confidence)} probability · N{o.nitrogen:g} P{o.phosphorus:g} K{o.potassium:g}, pH {o.ph:g}"),
    "disease": HistoryType("disease", "Disease detection", "bi-bug", "disease_detection.DiseaseDetection",
                           "apps.disease_detection.serializers.DiseaseDetectionSerializer", ["display_name", "crop"],
                           lambda o: o.display_name,
                           lambda o: f"{_pct(o.confidence)} confidence" + (" · low confidence" if o.is_uncertain else "")),
    "price": HistoryType("price", "Price forecast", "bi-graph-up-arrow", "price_forecasting.PriceForecast",
                         "apps.price_forecasting.serializers.PriceForecastSerializer", ["commodity", "market"],
                         lambda o: f"{o.commodity} @ {o.market}",
                         lambda o: f"Rs {o.predicted_price:,.0f}/q in {o.horizon_weeks} wk · {o.trend} ({o.trend_pct:+.1f}%)"),
    "fertilizer": HistoryType("fertilizer", "Fertilizer advice", "bi-droplet-half", "fertilizer.FertilizerRecommendation",
                              "apps.fertilizer.serializers.FertilizerRecommendationSerializer", ["crop"],
                              lambda o: f"Fertilizer plan for {o.crop.title()}",
                              lambda o: o.result.get("summary", "")[:140]),
    "irrigation": HistoryType("irrigation", "Irrigation advice", "bi-moisture", "irrigation.IrrigationRecommendation",
                              "apps.irrigation.serializers.IrrigationRecommendationSerializer", ["crop"],
                              lambda o: f"Irrigation for {o.crop.title()}",
                              lambda o: f"{o.priority.title()} priority · {o.net_irrigation_mm:g} mm net"),
    "weather": HistoryType("weather", "Weather snapshot", "bi-cloud-sun", "weather.WeatherRecord",
                           "apps.weather.serializers.WeatherRecordSerializer", ["location_name"],
                           lambda o: f"Weather: {o.location_name or f'{o.latitude:.2f}, {o.longitude:.2f}'}",
                           lambda o: f"{o.current.get('temperature_c')} °C, {o.current.get('description', '')} · {len(o.alerts)} alert(s)"),
    "report": HistoryType("report", "Saved report", "bi-file-earmark-pdf", "reports.SavedReport",
                          "apps.reports.serializers.SavedReportSerializer", ["title", "notes"],
                          lambda o: o.title, lambda o: "PDF report"),
}


def queryset(user, key: str, q: str = "", date_from=None, date_to=None):
    t = TYPES[key]
    qs = t.model.objects.filter(user=user)
    if q:
        cond = Q()
        for f in t.search_fields:
            cond |= Q(**{f"{f}__icontains": q})
        qs = qs.filter(cond)
    if date_from:
        qs = qs.filter(created_at__date__gte=date_from)
    if date_to:
        qs = qs.filter(created_at__date__lte=date_to)
    return qs.order_by("-created_at")


def item(key: str, obj) -> dict:
    t = TYPES[key]
    return {"type": key, "type_label": t.label, "icon": t.icon, "id": obj.id, "title": t.title(obj),
            "summary": t.summary(obj), "created_at": obj.created_at}


def combined(user, types=None, q="", date_from=None, date_to=None, per_type_limit=200) -> list[dict]:
    items = []
    for key in types or TYPES:
        items += [item(key, o) for o in queryset(user, key, q, date_from, date_to)[:per_type_limit]]
    items.sort(key=lambda i: i["created_at"], reverse=True)
    return items


def paginate(items, page, per_page=10):
    p = Paginator(items, per_page)
    return p.get_page(page)


def counts(user) -> dict:
    return {k: t.model.objects.filter(user=user).count() for k, t in TYPES.items()}
