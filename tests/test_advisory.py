"""Fertilizer, irrigation and assistant modules."""
import re
from unittest import mock

import pytest

from apps.assistant.models import ChatMessage
from apps.fertilizer.models import FertilizerRecommendation
from apps.irrigation.models import IrrigationRecommendation
from services import assistant_service, fertilizer_service, irrigation_service
from services.exceptions import InvalidInputError

from .test_weather import fake_response, payload

pytestmark = pytest.mark.django_db


class TestFertilizer:
    def test_detects_deficiencies(self):
        r = fertilizer_service.recommend(crop="wheat", growth_stage="vegetative", nitrogen=200, phosphorus=8,
                                         potassium=300, ph=7.0, soil_type="alluvial")
        status = {a["nutrient"]: a for a in r["nutrient_assessment"]}
        assert status["nitrogen"]["deficient"] and status["phosphorus"]["deficient"]
        assert status["potassium"]["status"] == "high" and not status["potassium"]["deficient"]
        cats = [c["category"] for c in r["fertilizer_categories"]]
        assert "Nitrogenous fertilizers" in cats and "Phosphatic fertilizers" in cats and "Potassic fertilizers" not in cats

    def test_legume_nitrogen_need_reduced(self):
        r = fertilizer_service.recommend(crop="chickpea", growth_stage="pre_sowing", nitrogen=150, phosphorus=15,
                                         potassium=150, ph=7.2)
        n = next(a for a in r["nutrient_assessment"] if a["nutrient"] == "nitrogen")
        assert n["need"] == "low" and "legume" in n["reason"]

    def test_ph_advice_and_no_doses(self):
        r = fertilizer_service.recommend(crop="rice", growth_stage="vegetative", nitrogen=300, phosphorus=12,
                                         potassium=120, ph=5.0)
        assert r["ph"]["class"] == "strongly acidic" and "lime requirement" in r["ph"]["advice"]
        assert r["doses_provided"] is False
        text = str(r).lower()
        assert not re.search(r"\d+\s*(kg|g|ml|l)\s*/\s*(acre|ha|hectare)", text)  # no dosage strings

    def test_invalid_inputs(self, api):
        with pytest.raises(InvalidInputError):
            fertilizer_service.recommend(crop="durian", growth_stage="vegetative", nitrogen=1, phosphorus=1, potassium=1, ph=7)
        r = api.post("/api/fertilizer/recommend/", {"crop": "rice", "growth_stage": "vegetative", "nitrogen": -1,
                                                    "phosphorus": 1, "potassium": 1, "ph": 7}, format="json")
        assert r.status_code == 400

    def test_api_saves_record(self, api, user):
        r = api.post("/api/fertilizer/recommend/", {"crop": "tomato", "growth_stage": "flowering", "nitrogen": 250,
                                                    "phosphorus": 20, "potassium": 100, "ph": 6.5, "soil_type": "red"}, format="json")
        assert r.status_code == 201 and FertilizerRecommendation.objects.filter(user=user).count() == 1
        assert api.get("/api/fertilizer/options/").json()["data"]["crops"]["tomato"] == "Tomato"


class TestIrrigation:
    base = dict(crop="wheat", soil_type="loamy", growth_stage="flowering", temperature=30, rainfall_forecast_mm=0)

    def test_dry_soil_high_priority(self):
        r = irrigation_service.recommend(**self.base, soil_moisture=13)
        assert r["priority"] == "high" and r["water_requirement"]["net_irrigation_mm"] > 0
        w = r["water_requirement"]
        assert abs(w["litres_per_acre_net"] - w["net_irrigation_mm"] * 4046.86) <= 0.05 * 4046.86  # 1 mm/acre = 4046.86 L

    def test_wet_soil_low_priority(self):
        r = irrigation_service.recommend(**self.base, soil_moisture=28)
        assert r["priority"] == "low" and r["water_requirement"]["net_irrigation_mm"] == 0

    def test_rain_forecast_delays_irrigation(self):
        dry = irrigation_service.recommend(**{**self.base, "growth_stage": "vegetative"}, soil_moisture=17)
        # wheat root zone at vegetative stage ≈ 90 cm -> depletion ≈ 99 mm; 150 mm forecast -> 120 mm effective
        wet = irrigation_service.recommend(**{**self.base, "growth_stage": "vegetative", "rainfall_forecast_mm": 150}, soil_moisture=17)
        assert dry["priority"] in ("medium", "high") and wet["priority"] == "low"
        assert wet["rainfall_adjustment"]["effective_mm"] == 120.0

    def test_paddy_rules(self):
        r = irrigation_service.recommend(crop="rice", soil_type="clay", growth_stage="flowering", soil_moisture=30,
                                         temperature=32, rainfall_forecast_mm=0)
        assert r["priority"] == "high" and "standing water" in r["recommendation"]
        r = irrigation_service.recommend(crop="rice", soil_type="clay", growth_stage="maturity", soil_moisture=30,
                                         temperature=32, rainfall_forecast_mm=0)
        assert r["priority"] == "low"

    def test_et0_source(self):
        assert "Blaney" in irrigation_service.recommend(**self.base, soil_moisture=20)["water_requirement"]["et0_source"]
        assert "Open-Meteo" in irrigation_service.recommend(**self.base, soil_moisture=20, et0_mm=5)["water_requirement"]["et0_source"]

    @pytest.mark.parametrize("kw", [{"soil_type": "moon"}, {"crop": "unknown"}, {"growth_stage": "x"}, {"soil_moisture": 120}])
    def test_invalid(self, kw):
        args = {**self.base, "soil_moisture": 20, **kw}
        with pytest.raises(InvalidInputError):
            irrigation_service.recommend(**args)

    def test_api_with_live_weather(self, api, user):
        user.profile.latitude, user.profile.longitude, user.profile.land_area_acres = 21.25, 81.63, 2
        user.profile.save()
        with mock.patch("services.weather_service.requests.get", return_value=fake_response(json_data=payload())):
            r = api.post("/api/irrigation/recommend/", {"crop": "maize", "soil_type": "loamy", "growth_stage": "vegetative",
                                                        "soil_moisture": 16, "use_weather_forecast": True}, format="json")
        assert r.status_code == 201, r.json()
        d = r.json()["data"]
        assert d["weather_used"]["rainfall_next_3_days_mm"] == 72.0 and d["water_requirement"]["area_acres"] == 2
        assert IrrigationRecommendation.objects.filter(user=user).count() == 1

    def test_api_requires_temperature_without_forecast(self, api):
        r = api.post("/api/irrigation/recommend/", {"crop": "maize", "soil_type": "loamy", "growth_stage": "vegetative",
                                                    "soil_moisture": 16}, format="json")
        assert r.status_code == 400


class TestAssistant:
    def test_grounded_answer(self):
        a = assistant_service.RetrievalProvider().answer("How can I prevent blast disease in my paddy?")
        assert a.grounded and a.sources and "blast" in a.text.lower()

    def test_uncertain_when_not_in_knowledge_base(self):
        a = assistant_service.RetrievalProvider().answer("Who won the cricket world cup in 1983?")
        assert not a.grounded and "Krishi Vigyan Kendra" in a.text and not a.sources

    @pytest.mark.parametrize("q,expected_topic", [
        ("when to irrigate my field", "Irrigation"), ("what is MSP", "Market prices"),
        ("soil ph is acidic what to do", "Soil health"), ("signs of nitrogen deficiency yellow leaves", "Fertilizer"),
    ])
    def test_topics(self, q, expected_topic):
        a = assistant_service.RetrievalProvider().answer(q)
        assert a.grounded and a.sources[0]["topic"] == expected_topic

    def test_chat_api_history_and_clear(self, api, user, other_api):
        r = api.post("/api/assistant/chat/", {"message": "What are biofertilizers?"}, format="json")
        assert r.status_code == 201 and r.json()["data"]["grounded"]
        assert ChatMessage.objects.filter(user=user).count() == 2
        assert len(api.get("/api/assistant/history/").json()["data"]["messages"]) == 2
        assert other_api.get("/api/assistant/history/").json()["data"]["messages"] == []  # private
        assert api.delete("/api/assistant/history/").json()["data"]["deleted"] == 2

    def test_empty_message_rejected(self, api):
        assert api.post("/api/assistant/chat/", {"message": "   "}, format="json").status_code == 400

    def test_llm_provider_falls_back_without_backend(self, settings, monkeypatch):
        settings.ASSISTANT_PROVIDER = "llm"
        monkeypatch.delenv("ASSISTANT_LLM_BACKEND", raising=False)
        assert isinstance(assistant_service.get_provider(), assistant_service.RetrievalProvider)
