import io

import pytest
from django.core.cache import cache
from PIL import Image
from rest_framework.test import APIClient

from services import model_registry


@pytest.fixture(autouse=True)
def _isolate(settings, tmp_path):
    """Fresh cache (throttles, lockouts, weather) and a temporary media dir per test."""
    cache.clear()
    settings.MEDIA_ROOT = tmp_path / "media"
    yield
    cache.clear()


@pytest.fixture
def password():
    return "Str0ng-Passw0rd!"


@pytest.fixture
def user(django_user_model, password):
    return django_user_model.objects.create_user(email="farmer@example.com", password=password, full_name="Ravi Kumar")


@pytest.fixture
def other_user(django_user_model, password):
    return django_user_model.objects.create_user(email="other@example.com", password=password, full_name="Sita Devi")


@pytest.fixture
def admin_user(django_user_model, password):
    return django_user_model.objects.create_superuser(email="admin@example.com", password=password, full_name="Admin")


@pytest.fixture
def api(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


@pytest.fixture
def other_api(other_user):
    c = APIClient()
    c.force_authenticate(other_user)
    return c


@pytest.fixture
def anon_api():
    return APIClient()


@pytest.fixture
def no_models(settings, tmp_path):
    """Point the model registry at an empty directory (simulates missing artefacts)."""
    settings.ML_MODELS_DIR = tmp_path / "no_models"
    model_registry.clear()
    yield
    model_registry.clear()


def make_image_bytes(fmt="JPEG", size=(256, 256), color=(60, 140, 60)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, fmt)
    return buf.getvalue()


@pytest.fixture
def leaf_jpeg():
    return make_image_bytes()


CROP_INPUT = {"nitrogen": 90, "phosphorus": 42, "potassium": 43, "ph": 6.5, "temperature": 20.9,
              "humidity": 82.0, "rainfall": 202.9}


@pytest.fixture
def crop_input():
    return dict(CROP_INPUT)
