"""Plant disease detection inference.

Loads the trained MobileNetV2 weights once (CPU/GPU auto-detected) and
returns the predicted class, its softmax probability, the top-3 classes and
general advisory information. If the weights are missing a
ModelUnavailableError is raised - no prediction is ever fabricated.
"""
from __future__ import annotations

import io
import json
import logging
from functools import lru_cache

from django.conf import settings
from PIL import Image, UnidentifiedImageError

from . import disease_model as dm
from . import model_registry as registry
from .exceptions import InvalidInputError, ModelUnavailableError

logger = logging.getLogger("agriveer.disease")
MODULE = "disease_detection"
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
MIN_SIDE, MAX_SIDE = 64, 8000


@lru_cache(maxsize=1)
def knowledge() -> dict:
    return json.loads((settings.KNOWLEDGE_DIR / "diseases.json").read_text(encoding="utf-8"))


def is_available() -> bool:
    d = registry.models_dir() / MODULE
    return (d / "model.pt").exists() and (d / "metadata.json").exists()


def _load():
    import torch

    d = registry.models_dir() / MODULE
    if not is_available():
        raise ModelUnavailableError(
            "Disease detection weights are not available. Download the dataset and run "
            "python scripts/train_disease_model.py to train the model."
        )
    meta = registry.read_metadata(MODULE)
    device = dm.select_device(settings.ML_DEVICE)
    net = dm.build_model(len(meta["classes"]), pretrained=False)
    state = torch.load(d / "model.pt", map_location="cpu", weights_only=True)
    net.load_state_dict(state)
    net.eval().to(device)
    logger.info("Disease model loaded on %s (%d classes)", device, len(meta["classes"]))
    return {"net": net, "meta": meta, "device": device, "transform": dm.eval_transform()}


def get_model():
    return registry.get(f"{MODULE}:model", _load)


def validate_image(uploaded) -> tuple[Image.Image, bytes]:
    """Validate an uploaded file and return (RGB image, sanitised JPEG bytes)."""
    max_bytes = int(settings.DISEASE_MAX_UPLOAD_MB * 1024 * 1024)
    size = getattr(uploaded, "size", None)
    if size is not None and size > max_bytes:
        raise InvalidInputError(f"Image is too large. Maximum size is {settings.DISEASE_MAX_UPLOAD_MB:g} MB.")
    raw = uploaded.read()
    if len(raw) > max_bytes:
        raise InvalidInputError(f"Image is too large. Maximum size is {settings.DISEASE_MAX_UPLOAD_MB:g} MB.")
    if not raw:
        raise InvalidInputError("The uploaded file is empty.")
    try:
        probe = Image.open(io.BytesIO(raw))
        fmt = probe.format
        probe.verify()
        img = Image.open(io.BytesIO(raw))
        img.load()
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError):
        raise InvalidInputError("The file is not a valid image.")
    if fmt not in ALLOWED_FORMATS:
        raise InvalidInputError("Only JPEG, PNG or WEBP images are supported.")
    w, h = img.size
    if min(w, h) < MIN_SIDE or max(w, h) > MAX_SIDE:
        raise InvalidInputError(f"Image dimensions must be between {MIN_SIDE} and {MAX_SIDE} pixels.")
    img = img.convert("RGB")
    stored = img.copy()
    stored.thumbnail((1024, 1024))
    buf = io.BytesIO()
    stored.save(buf, "JPEG", quality=90)  # re-encode: strips EXIF/GPS metadata and any embedded payload
    return img, buf.getvalue()


def predict(img: Image.Image, top_k: int = 3) -> dict:
    import torch

    m = get_model()
    meta, classes = m["meta"], m["meta"]["classes"]
    x = m["transform"](img).unsqueeze(0).to(m["device"])
    with torch.no_grad():
        probs = torch.softmax(m["net"](x), dim=1)[0].cpu().numpy()
    order = probs.argsort()[::-1]
    best = classes[order[0]]
    conf = float(probs[order[0]])
    kb = knowledge()
    info = kb.get(best, {})
    uncertain = conf < settings.DISEASE_MIN_CONFIDENCE
    return {
        "predicted_class": best,
        "display_name": info.get("display_name", best.replace("___", " - ").replace("_", " ")),
        "crop": info.get("crop", best.split("___")[0]),
        "is_healthy": bool(info.get("is_healthy", "healthy" in best.lower())),
        "confidence": round(conf, 4),
        "is_uncertain": uncertain,
        "uncertainty_message": (
            f"Confidence is below {settings.DISEASE_MIN_CONFIDENCE:.0%}. The image may be unclear, show a crop/disease "
            "the model was not trained on, or contain multiple problems. Retake a clear photo of a single leaf "
            "in daylight, or consult an expert." if uncertain else None),
        "top_predictions": [
            {"class": classes[i], "display_name": kb.get(classes[i], {}).get("display_name", classes[i]),
             "probability": round(float(probs[i]), 4)} for i in order[:top_k]
        ],
        "pathogen": info.get("pathogen"),
        "symptoms": info.get("symptoms", []),
        "prevention": info.get("prevention", []),
        "management": info.get("management", []),
        "disclaimer": kb["_meta"]["disclaimer"],
        "supported_classes": [kb.get(c, {}).get("display_name", c) for c in classes],
        "model": {"architecture": "MobileNetV2", "version": meta["version"], "device": str(m["device"]),
                  "test_accuracy": meta["test_metrics"]["accuracy"]},
    }
