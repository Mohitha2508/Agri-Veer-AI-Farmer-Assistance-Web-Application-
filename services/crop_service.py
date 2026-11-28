"""Crop recommendation inference + explanation.

The confidence reported is the selected model's predicted class probability
(predict_proba) for the recommended crop. The explanation combines the
model's global feature importances with a comparison of the farmer's inputs
against the typical (10th-90th percentile) conditions of the recommended crop
in the training data.
"""
from __future__ import annotations

from typing import Any

import joblib
import numpy as np
import pandas as pd

from . import model_registry as registry
from .exceptions import InvalidInputError, ModelUnavailableError

MODULE = "crop_recommendation"

# API field name -> (model feature, label, unit, min, max)
FIELDS = {
    "nitrogen": ("N", "Nitrogen (N)", "", 0, 300),
    "phosphorus": ("P", "Phosphorus (P)", "", 0, 300),
    "potassium": ("K", "Potassium (K)", "", 0, 300),
    "temperature": ("temperature", "Temperature", "°C", -10, 60),
    "humidity": ("humidity", "Humidity", "%", 0, 100),
    "ph": ("ph", "Soil pH", "", 0, 14),
    "rainfall": ("rainfall", "Rainfall", "mm", 0, 5000),
}
FEATURE_LABEL = {v[0]: v[1] for v in FIELDS.values()}


def _load():
    path = registry.models_dir() / MODULE / "model.joblib"
    if not path.exists():
        raise ModelUnavailableError("Crop recommendation model is not trained yet. Run: python scripts/train_crop_model.py")
    bundle = joblib.load(path)
    bundle["metadata"] = registry.read_metadata(MODULE)
    return bundle


def get_model() -> dict:
    return registry.get(f"{MODULE}:model", _load)


def is_available() -> bool:
    return (registry.models_dir() / MODULE / "model.joblib").exists()


def _ph_label(ph: float) -> str:
    if ph < 5.5:
        return "strongly acidic"
    if ph < 6.5:
        return "slightly acidic"
    if ph <= 7.5:
        return "neutral"
    if ph <= 8.5:
        return "slightly alkaline"
    return "strongly alkaline"


def condition_summary(v: dict) -> list[dict]:
    def band(x, cuts, labels):
        for c, lab in zip(cuts, labels):
            if x < c:
                return lab
        return labels[-1]

    return [
        {"parameter": "Soil pH", "value": v["ph"], "assessment": _ph_label(v["ph"])},
        {"parameter": "Temperature", "value": v["temperature"], "unit": "°C",
         "assessment": band(v["temperature"], [15, 25, 32], ["cool", "mild", "warm", "hot"])},
        {"parameter": "Humidity", "value": v["humidity"], "unit": "%",
         "assessment": band(v["humidity"], [40, 70], ["dry", "moderate", "humid"])},
        {"parameter": "Rainfall", "value": v["rainfall"], "unit": "mm",
         "assessment": band(v["rainfall"], [60, 150], ["low", "moderate", "high"])},
        {"parameter": "N : P : K", "value": f"{v['nitrogen']:g} : {v['phosphorus']:g} : {v['potassium']:g}",
         "assessment": "relative nutrient levels on the training-data scale"},
    ]


def validate(values: dict) -> dict:
    clean = {}
    for name, (_, label, _, lo, hi) in FIELDS.items():
        if values.get(name) is None:
            raise InvalidInputError(f"{label} is required.")
        try:
            x = float(values[name])
        except (TypeError, ValueError):
            raise InvalidInputError(f"{label} must be a number.")
        if not np.isfinite(x) or x < lo or x > hi:
            raise InvalidInputError(f"{label} must be between {lo} and {hi}.")
        clean[name] = x
    clean["soil_type"] = (values.get("soil_type") or "").strip().lower()
    return clean


def recommend(values: dict, top_k: int = 5) -> dict[str, Any]:
    v = validate(values)
    bundle = get_model()
    meta = bundle["metadata"]
    features = bundle["features"]
    row = pd.DataFrame([{FIELDS[k][0]: v[k] for k in FIELDS}])[features]
    proba = bundle["pipeline"].predict_proba(row)[0]
    order = np.argsort(proba)[::-1]
    classes = bundle["classes"]
    best = classes[order[0]]
    alternatives = [
        {"crop": classes[i], "probability": round(float(proba[i]), 4)}
        for i in order[1:top_k] if proba[i] >= 0.005
    ]

    profile = meta["crop_profiles"].get(best, {})
    comparisons = []
    for name, (feat, label, unit, _, _) in FIELDS.items():
        p = profile.get(feat)
        if not p:
            continue
        x = v[name]
        status = "within" if p["p10"] <= x <= p["p90"] else ("below" if x < p["p10"] else "above")
        comparisons.append({
            "feature": feat, "label": label, "unit": unit, "value": x, "status": status,
            "typical_range": [p["p10"], p["p90"]], "typical_mean": p["mean"],
            "importance": meta["feature_importances"].get(feat, 0.0),
        })
    comparisons.sort(key=lambda c: -c["importance"])

    warnings = []
    for name, (feat, label, _, _, _) in FIELDS.items():
        lo, hi = meta["feature_ranges"][feat]
        if not lo <= v[name] <= hi:
            warnings.append(f"{label} ({v[name]:g}) is outside the training data range ({lo:g}-{hi:g}); "
                            "the prediction is an extrapolation and less reliable.")
    if v["soil_type"]:
        warnings.append("Soil type is recorded for context only; the training dataset has no soil-type feature.")

    within = [c["label"] for c in comparisons if c["status"] == "within"]
    outside = [f"{c['label']} is {c['status']} the typical range" for c in comparisons if c["status"] != "within"]
    top_feats = [FEATURE_LABEL[f] for f in list(meta["feature_importances"])[:3]]
    narrative = (
        f"The {meta['model_name']} model is most sensitive to {', '.join(top_feats)}. "
        f"Your inputs match typical {best} growing conditions for {len(within)} of {len(comparisons)} parameters"
        + (f"; note: {'; '.join(outside)}." if outside else ".")
    )
    confidence = float(proba[order[0]])
    return {
        "recommended_crop": best,
        "confidence": round(confidence, 4),
        "confidence_definition": "Model class probability for the recommended crop (0-1).",
        "confidence_level": "high" if confidence >= 0.7 else ("medium" if confidence >= 0.4 else "low"),
        "alternatives": alternatives,
        "condition_summary": condition_summary(v),
        "explanation": {
            "narrative": narrative,
            "feature_importances": meta["feature_importances"],
            "comparisons": comparisons,
            "warnings": warnings,
        },
        "model": {"name": meta["model_name"], "version": meta["version"],
                  "test_accuracy": meta["test_metrics"]["accuracy"], "test_f1_macro": meta["test_metrics"]["f1_macro"]},
        "inputs": v,
    }
