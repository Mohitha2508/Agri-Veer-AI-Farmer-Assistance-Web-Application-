"""Thread-safe, lazily-loaded model cache shared by all ML services.

Models are loaded once per process on first use and kept in memory. The
admin dashboard uses ``status()`` to show which artefacts are available.
"""
from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Any, Callable

from django.conf import settings

from .exceptions import ModelUnavailableError

logger = logging.getLogger("agriveer.models")
_lock = threading.Lock()
_cache: dict[str, Any] = {}


def models_dir() -> Path:
    return Path(settings.ML_MODELS_DIR)


def get(key: str, loader: Callable[[], Any]) -> Any:
    if key in _cache:
        return _cache[key]
    with _lock:
        if key not in _cache:
            logger.info("Loading model artefact: %s", key)
            _cache[key] = loader()
    return _cache[key]


def clear() -> None:
    with _lock:
        _cache.clear()


def read_metadata(module: str) -> dict:
    path = models_dir() / module / "metadata.json"
    if not path.exists():
        raise ModelUnavailableError(
            f"No trained {module.replace('_', ' ')} model found. Run scripts/train_{_script(module)}_model.py."
        )
    return json.loads(path.read_text())


def _script(module: str) -> str:
    return {"crop_recommendation": "crop", "disease_detection": "disease", "price_forecasting": "price"}.get(module, module)


def status() -> dict:
    out = {}
    for module, artefact in [("crop_recommendation", "model.joblib"), ("disease_detection", "model.pt"),
                             ("price_forecasting", "model.joblib")]:
        path = models_dir() / module / artefact
        info = {"available": path.exists(), "artefact": str(path.relative_to(settings.BASE_DIR)) if path.is_relative_to(settings.BASE_DIR) else str(path)}
        if path.exists():
            try:
                info["metadata"] = read_metadata(module)
            except Exception as exc:  # pragma: no cover
                info["error"] = str(exc)
        info["loaded"] = any(k.startswith(module) for k in _cache)
        out[module] = info
    return out
