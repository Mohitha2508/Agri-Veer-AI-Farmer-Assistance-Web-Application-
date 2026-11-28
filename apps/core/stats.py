"""Aggregate statistics for the admin dashboard (no personal data exposed)."""
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db.models import Count
from django.db.models.functions import TruncDate
from django.utils import timezone

from apps.farmers import history
from services import model_registry


def application_stats() -> dict:
    User = get_user_model()
    since = timezone.now() - timedelta(days=30)
    usage = {}
    for key, t in history.TYPES.items():
        qs = t.model.objects.all()
        usage[key] = {"label": t.label, "total": qs.count(), "last_30_days": qs.filter(created_at__gte=since).count()}
    days = [timezone.localdate() - timedelta(days=i) for i in range(13, -1, -1)]
    daily = {d: 0 for d in days}
    for key in ("crop", "disease", "price", "fertilizer", "irrigation"):
        rows = (history.TYPES[key].model.objects.filter(created_at__date__gte=days[0])
                .annotate(d=TruncDate("created_at")).values("d").annotate(n=Count("id")))
        for r in rows:
            if r["d"] in daily:
                daily[r["d"]] += r["n"]
    from apps.crop_recommendation.models import CropRecommendation
    from apps.disease_detection.models import DiseaseDetection

    return {
        "farmers": User.objects.filter(is_staff=False).count(),
        "active_farmers": User.objects.filter(is_staff=False, is_active=True).count(),
        "new_farmers_30d": User.objects.filter(is_staff=False, date_joined__gte=since).count(),
        "admins": User.objects.filter(is_staff=True).count(),
        "usage": usage,
        "daily_activity": [{"date": d.isoformat(), "count": n} for d, n in daily.items()],
        "top_crops": list(CropRecommendation.objects.values("recommended_crop").annotate(n=Count("id")).order_by("-n")[:6]),
        "top_diseases": list(DiseaseDetection.objects.values("display_name").annotate(n=Count("id")).order_by("-n")[:6]),
    }


def model_info() -> dict:
    st = model_registry.status()
    out = {}
    for module, info in st.items():
        meta = info.get("metadata") or {}
        entry = {"available": info["available"], "loaded": info["loaded"], "artefact": info["artefact"],
                 "version": meta.get("version"), "trained_at": meta.get("trained_at")}
        if module == "crop_recommendation" and meta:
            entry.update(name=meta["model_name"], metrics={"Test accuracy": meta["test_metrics"]["accuracy"],
                                                           "Test macro-F1": meta["test_metrics"]["f1_macro"]},
                         comparison={k: v["cv_f1_macro_mean"] for k, v in meta["cv_results"].items()},
                         comparison_label="5-fold CV macro-F1")
        elif module == "disease_detection" and meta:
            entry.update(name=meta["architecture"], metrics={"Test accuracy": meta["test_metrics"]["accuracy"],
                                                             "Test macro-F1": meta["test_metrics"]["f1_macro"]},
                         classes=len(meta["classes"]), device=meta.get("device"))
        elif module == "price_forecasting" and meta:
            h4 = meta["test_by_horizon"].get("4", {})
            entry.update(name=meta["model_name"], metrics={
                "Test MAE 1-wk (Rs/q)": meta["test_one_step"]["mae"],
                "Test MAE 4-wk (Rs/q)": h4.get("model", {}).get("mae"),
                "Naive MAE 4-wk (Rs/q)": h4.get("naive", {}).get("mae"),
                "Test MAPE 1-wk (%)": meta["test_one_step"]["mape_pct"]},
                comparison={k: v.get("valid_multi_horizon_mae") for k, v in meta["comparison"].items()},
                comparison_label="Validation mean MAE, 1-12 weeks (Rs/q)")
        out[module] = entry
    return out


def _count_files(path: Path, pattern="*") -> int:
    return sum(1 for _ in path.rglob(pattern)) if path.exists() else 0


def dataset_info() -> list[dict]:
    base = settings.BASE_DIR / "datasets"
    info = []
    try:
        crop = model_registry.read_metadata("crop_recommendation")["dataset"]
        info.append({"name": "Crop recommendation", "detail": f"{crop['rows_clean']} rows, {crop['classes']} crops",
                     "source": "Crop Recommendation dataset (N, P, K, temperature, humidity, pH, rainfall)"})
    except Exception:
        info.append({"name": "Crop recommendation", "detail": "not trained", "source": "-"})
    try:
        d = model_registry.read_metadata("disease_detection")["dataset"]
        info.append({"name": "Plant disease images", "detail": f"{d['images']} images, {len(d['per_class'])} classes",
                     "source": "; ".join(d["sources"])})
    except Exception:
        info.append({"name": "Plant disease images", "detail": f"{_count_files(base / 'disease' / 'images', '*.jpg')} images on disk (model not trained)",
                     "source": "PlantVillage + rice leaf disease dataset"})
    try:
        p = model_registry.read_metadata("price_forecasting")["data"]
        info.append({"name": "Market prices", "detail": f"{p['rows_clean']:,} clean daily records → {p['series_kept']} weekly series, "
                                                        f"{p['first_week']} to {p['last_week']}", "source": p["source"]})
    except Exception:
        info.append({"name": "Market prices", "detail": "not trained", "source": "AGMARKNET"})
    return info
