import pytest

from apps.crop_recommendation.models import CropRecommendation
from services import crop_service
from services.exceptions import InvalidInputError

pytestmark = pytest.mark.django_db
needs_model = pytest.mark.skipif(not crop_service.is_available(), reason="crop model not trained")


@needs_model
class TestCropModel:
    def test_service_returns_structured_recommendation(self, crop_input):
        r = crop_service.recommend(crop_input)
        assert r["recommended_crop"] in crop_service.get_model()["classes"]
        assert 0 < r["confidence"] <= 1
        assert all(a["probability"] <= r["confidence"] for a in r["alternatives"])
        assert r["explanation"]["comparisons"] and r["explanation"]["narrative"]
        assert {c["parameter"] for c in r["condition_summary"]} >= {"Soil pH", "Rainfall"}

    def test_known_rice_sample(self, crop_input):
        # First row of the public dataset (label: rice) – the trained model should recover it.
        assert crop_service.recommend(crop_input)["recommended_crop"] == "rice"

    def test_api_saves_history_record(self, api, user, crop_input):
        r = api.post("/api/crop/recommend/", crop_input, format="json")
        assert r.status_code == 201, r.json()
        body = r.json()
        assert body["success"] and body["data"]["record_id"]
        rec = CropRecommendation.objects.get(pk=body["data"]["record_id"])
        assert rec.user == user and rec.recommended_crop == body["data"]["recommended_crop"]

    def test_extrapolation_warning(self, crop_input):
        crop_input["rainfall"] = 2000
        assert any("outside the training data range" in w for w in crop_service.recommend(crop_input)["explanation"]["warnings"])

    def test_model_info_endpoint_reports_real_metrics(self, api):
        d = api.get("/api/crop/model/").json()["data"]
        assert set(d["cv_results"]) == {"DecisionTree", "RandomForest", "XGBoost"}
        assert d["model_name"] in d["cv_results"]
        assert 0 < d["test_metrics"]["accuracy"] <= 1


class TestCropValidation:
    @pytest.mark.parametrize("field,value", [("ph", 15), ("ph", -1), ("humidity", 120), ("nitrogen", -5),
                                             ("rainfall", 99999), ("temperature", 80)])
    def test_out_of_range_inputs_rejected(self, api, crop_input, field, value):
        crop_input[field] = value
        r = api.post("/api/crop/recommend/", crop_input, format="json")
        assert r.status_code == 400 and field in r.json()["error"]["details"]

    def test_missing_and_non_numeric_inputs(self, api, crop_input):
        bad = dict(crop_input)
        bad.pop("ph")
        assert api.post("/api/crop/recommend/", bad, format="json").status_code == 400
        bad = dict(crop_input, nitrogen="abc")
        assert api.post("/api/crop/recommend/", bad, format="json").status_code == 400
        assert CropRecommendation.objects.count() == 0

    def test_service_level_validation(self, crop_input):
        with pytest.raises(InvalidInputError):
            crop_service.validate({**crop_input, "ph": float("nan")})

    def test_missing_model_returns_503_not_fake_result(self, api, crop_input, no_models):
        r = api.post("/api/crop/recommend/", crop_input, format="json")
        assert r.status_code == 503 and r.json()["error"]["code"] == "model_not_available"
        assert CropRecommendation.objects.count() == 0
