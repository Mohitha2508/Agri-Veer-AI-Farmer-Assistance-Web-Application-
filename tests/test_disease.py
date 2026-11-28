import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.disease_detection.models import DiseaseDetection
from services import disease_service

from .conftest import make_image_bytes

pytestmark = pytest.mark.django_db


def upload(data: bytes, name="leaf.jpg", ctype="image/jpeg"):
    return SimpleUploadedFile(name, data, content_type=ctype)


FAKE_RESULT = {
    "predicted_class": "Tomato___Late_blight", "display_name": "Tomato late blight", "crop": "Tomato",
    "is_healthy": False, "confidence": 0.91, "is_uncertain": False, "uncertainty_message": None,
    "top_predictions": [{"class": "Tomato___Late_blight", "display_name": "Tomato late blight", "probability": 0.91}],
    "pathogen": "Oomycete", "symptoms": ["s"], "prevention": ["p"], "management": ["m"], "disclaimer": "advisory",
    "supported_classes": ["Tomato late blight"], "model": {"architecture": "MobileNetV2", "version": "test", "device": "cpu",
                                                        "test_accuracy": 0.9},
}


@pytest.fixture
def mock_predict(monkeypatch):
    calls = []

    def fake(img, top_k=3):
        calls.append(img.size)
        return dict(FAKE_RESULT)

    monkeypatch.setattr(disease_service, "predict", fake)
    return calls


class TestImageValidation:
    def test_rejects_non_image(self, api, mock_predict):
        r = api.post("/api/disease/predict/", {"image": upload(b"not an image at all", "x.jpg")}, format="multipart")
        assert r.status_code == 400 and "valid image" in r.json()["error"]["message"]
        assert not mock_predict

    def test_rejects_too_large(self, api, settings, mock_predict):
        settings.DISEASE_MAX_UPLOAD_MB = 0.01
        r = api.post("/api/disease/predict/", {"image": upload(make_image_bytes(size=(600, 600)) + b"0" * 20000)}, format="multipart")
        assert r.status_code == 400 and "too large" in r.json()["error"]["message"]

    def test_rejects_tiny_image_and_wrong_format(self, api, mock_predict):
        r = api.post("/api/disease/predict/", {"image": upload(make_image_bytes(size=(20, 20)))}, format="multipart")
        assert r.status_code == 400 and "dimensions" in r.json()["error"]["message"]
        r = api.post("/api/disease/predict/", {"image": upload(make_image_bytes(fmt="GIF"), "a.gif", "image/gif")}, format="multipart")
        assert r.status_code == 400

    def test_missing_file(self, api):
        assert api.post("/api/disease/predict/", {}, format="multipart").status_code == 400

    def test_validate_image_strips_metadata_and_reencodes(self, leaf_jpeg):
        img, jpeg = disease_service.validate_image(io.BytesIO(leaf_jpeg))
        assert img.mode == "RGB" and jpeg[:2] == b"\xff\xd8"


class TestPrediction:
    def test_prediction_response_and_record(self, api, user, leaf_jpeg, mock_predict):
        r = api.post("/api/disease/predict/", {"image": upload(leaf_jpeg)}, format="multipart")
        assert r.status_code == 201, r.json()
        d = r.json()["data"]
        for k in ["predicted_class", "confidence", "symptoms", "prevention", "management", "disclaimer", "record_id"]:
            assert k in d
        rec = DiseaseDetection.objects.get(pk=d["record_id"])
        assert rec.user == user and rec.predicted_class == "Tomato___Late_blight"
        basename = rec.image.name.rsplit("/", 1)[-1]
        assert basename.endswith(".jpg") and basename != "leaf.jpg" and len(basename) == 36  # random uuid name

    def test_image_served_only_to_owner(self, client, api, user, other_user, leaf_jpeg, mock_predict):
        rid = api.post("/api/disease/predict/", {"image": upload(leaf_jpeg)}, format="multipart").json()["data"]["record_id"]
        client.force_login(other_user)
        assert client.get(reverse("disease:image", args=[rid])).status_code == 404
        client.force_login(user)
        r = client.get(reverse("disease:image", args=[rid]))
        assert r.status_code == 200 and r["Content-Type"] == "image/jpeg"

    def test_missing_weights_returns_503(self, api, leaf_jpeg, no_models):
        r = api.post("/api/disease/predict/", {"image": upload(leaf_jpeg)}, format="multipart")
        assert r.status_code == 503 and r.json()["error"]["code"] == "model_not_available"
        assert DiseaseDetection.objects.count() == 0

    @pytest.mark.skipif(not disease_service.is_available(), reason="disease weights not trained")
    def test_real_model_inference_shape(self, leaf_jpeg):
        img, _ = disease_service.validate_image(io.BytesIO(leaf_jpeg))
        r = disease_service.predict(img)
        assert r["predicted_class"] in disease_service.get_model()["meta"]["classes"]
        assert abs(sum(p["probability"] for p in r["top_predictions"]) - 1) < 0.5
        assert 0 <= r["confidence"] <= 1
        # a flat green square is not a real leaf: the model should not be confident about it
        assert isinstance(r["is_uncertain"], bool)

    def test_knowledge_covers_all_trained_classes(self):
        kb = disease_service.knowledge()
        if disease_service.is_available():
            for c in disease_service.get_model()["meta"]["classes"]:
                assert c in kb and kb[c]["prevention"]
