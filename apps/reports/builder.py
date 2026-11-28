"""Create a SavedReport for a farmer from their own saved records."""
import uuid

from django.core.files.base import ContentFile
from django.http import Http404

from apps.crop_recommendation.models import CropRecommendation
from apps.disease_detection.models import DiseaseDetection
from apps.fertilizer.models import FertilizerRecommendation
from apps.irrigation.models import IrrigationRecommendation
from apps.price_forecasting.models import PriceForecast
from apps.weather.models import WeatherRecord
from services import report_service

from .models import SavedReport

SOURCES = {
    "crop": CropRecommendation, "disease": DiseaseDetection, "price": PriceForecast,
    "fertilizer": FertilizerRecommendation, "irrigation": IrrigationRecommendation, "weather": WeatherRecord,
}


def create_report(user, title="", notes="", use_latest=True, **ids) -> SavedReport:
    chosen, includes = {}, {}
    for key, model in SOURCES.items():
        rid = ids.get(f"{key}_id")
        qs = model.objects.filter(user=user)  # ownership enforced here
        if rid:
            obj = qs.filter(pk=rid).first()
            if obj is None:
                raise Http404(f"{key} record {rid} not found")
        else:
            obj = qs.order_by("-created_at").first() if use_latest else None
        chosen[key] = obj
        if obj:
            includes[key] = obj.id
    pdf = report_service.build_report(user, **chosen)
    rep = SavedReport(user=user, title=title or report_service.default_title(), notes=notes, includes=includes)
    rep.file.save(f"{user.id}_{uuid.uuid4().hex}.pdf", ContentFile(pdf), save=False)
    rep.save()
    return rep
