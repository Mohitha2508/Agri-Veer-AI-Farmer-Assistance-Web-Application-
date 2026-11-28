from unittest import mock

import pytest
import requests

from apps.weather.models import WeatherRecord
from services import weather_service
from services.exceptions import ExternalServiceError, InvalidInputError

pytestmark = pytest.mark.django_db


def payload(rain=(0, 70, 2, 0, 0, 0, 0), tmax=(32, 33, 41, 30, 30, 30, 30)):
    days = [f"2026-11-{28 + i:02d}" if 28 + i <= 30 else f"2026-12-{28 + i - 30:02d}" for i in range(7)]
    return {
        "latitude": 21.25, "longitude": 81.63, "timezone": "Asia/Kolkata", "elevation": 298,
        "current": {"time": "2026-11-28T10:00", "temperature_2m": 27.5, "relative_humidity_2m": 88,
                    "precipitation": 0.0, "weather_code": 2, "wind_speed_10m": 8.0},
        "daily": {"time": days, "weather_code": [61] * 7, "temperature_2m_max": list(tmax),
                  "temperature_2m_min": [18] * 7, "precipitation_sum": list(rain),
                  "precipitation_probability_max": [80] * 7, "wind_speed_10m_max": [12, 45, 10, 10, 10, 10, 10],
                  "et0_fao_evapotranspiration": [4.1] * 7},
    }


def fake_response(status=200, json_data=None):
    r = mock.Mock()
    r.status_code = status
    r.json.return_value = json_data if json_data is not None else {}
    return r


class TestWeatherService:
    def test_parses_live_response_and_builds_alerts(self):
        with mock.patch("services.weather_service.requests.get", return_value=fake_response(json_data=payload())) as g:
            d = weather_service.get_forecast(21.25, 81.63)
        assert g.call_args.kwargs["timeout"] > 0  # timeouts always set
        assert d["current"]["temperature_c"] == 27.5 and len(d["daily"]) == 7
        types = {a["type"] for a in d["alerts"]}
        assert {"heavy_rain", "heat", "wind", "disease_risk"} <= types
        assert d["source"].startswith("Open-Meteo") and d["cached"] is False

    def test_results_are_cached(self):
        with mock.patch("services.weather_service.requests.get", return_value=fake_response(json_data=payload())) as g:
            weather_service.get_forecast(21.25, 81.63)
            d2 = weather_service.get_forecast(21.2501, 81.6299)  # same rounded key
        assert g.call_count == 1 and d2["cached"] is True

    @pytest.mark.parametrize("side_effect,status,body", [
        (requests.Timeout("slow"), None, None),
        (requests.ConnectionError("down"), None, None),
        (None, 500, {"reason": "boom"}),
        (None, 200, {"current": {}}),  # malformed payload
    ])
    def test_failures_raise_and_never_fabricate(self, side_effect, status, body):
        kw = {"side_effect": side_effect} if side_effect else {"return_value": fake_response(status, body)}
        with mock.patch("services.weather_service.requests.get", **kw):
            with pytest.raises(ExternalServiceError):
                weather_service.get_forecast(21.25, 81.63)

    def test_inconsistent_daily_lengths_rejected(self):
        p = payload()
        p["daily"]["precipitation_sum"] = [1, 2]
        with mock.patch("services.weather_service.requests.get", return_value=fake_response(json_data=p)):
            with pytest.raises(ExternalServiceError):
                weather_service.get_forecast(10, 10)

    @pytest.mark.parametrize("lat,lon", [(91, 0), (0, 181), ("abc", 1), (None, 2)])
    def test_location_validation(self, lat, lon):
        with pytest.raises(InvalidInputError):
            weather_service.validate_coordinates(lat, lon)

    def test_geocoding(self):
        data = {"results": [{"name": "Raipur", "admin1": "Chhattisgarh", "country": "India", "latitude": 21.23, "longitude": 81.63}]}
        with mock.patch("services.weather_service.requests.get", return_value=fake_response(json_data=data)):
            res = weather_service.search_locations("Raipur")
        assert res[0]["name"] == "Raipur, Chhattisgarh, India"
        with pytest.raises(InvalidInputError):
            weather_service.search_locations("x")


class TestWeatherAPI:
    def test_api_success_and_save(self, api, user):
        with mock.patch("services.weather_service.requests.get", return_value=fake_response(json_data=payload())):
            r = api.get("/api/weather/forecast/", {"lat": 21.25, "lon": 81.63, "save": "1", "location_name": "Raipur"})
        assert r.status_code == 200 and r.json()["data"]["record_id"]
        assert WeatherRecord.objects.get(user=user).location_name == "Raipur"

    def test_api_failure_returns_503_without_data(self, api):
        with mock.patch("services.weather_service.requests.get", side_effect=requests.Timeout()):
            r = api.get("/api/weather/forecast/", {"lat": 21.25, "lon": 81.63, "save": "1"})
        body = r.json()
        assert r.status_code == 503 and body["success"] is False and body["error"]["code"] == "external_service_error"
        assert "data" not in body and WeatherRecord.objects.count() == 0

    def test_api_uses_profile_coordinates_or_errors(self, api, user):
        assert api.get("/api/weather/forecast/").status_code == 400
        user.profile.latitude, user.profile.longitude = 21.25, 81.63
        user.profile.save()
        with mock.patch("services.weather_service.requests.get", return_value=fake_response(json_data=payload())) as g:
            assert api.get("/api/weather/forecast/").status_code == 200
        assert g.call_args.kwargs["params"]["latitude"] == 21.25

    def test_api_invalid_coordinates(self, api):
        assert api.get("/api/weather/forecast/", {"lat": 200, "lon": 0}).status_code == 400
