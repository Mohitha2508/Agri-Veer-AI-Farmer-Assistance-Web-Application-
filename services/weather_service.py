"""Open-Meteo weather integration with validation, timeouts and caching.

Only data actually returned by Open-Meteo is shown. On timeout, HTTP error
or malformed payload an ExternalServiceError is raised and the UI shows an
error - live weather is never fabricated.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

import requests
from django.conf import settings
from django.core.cache import cache

from .exceptions import ExternalServiceError, InvalidInputError

logger = logging.getLogger("agriveer.weather")

CURRENT_VARS = ["temperature_2m", "relative_humidity_2m", "precipitation", "weather_code", "wind_speed_10m"]
DAILY_VARS = ["weather_code", "temperature_2m_max", "temperature_2m_min", "precipitation_sum",
              "precipitation_probability_max", "wind_speed_10m_max", "et0_fao_evapotranspiration"]

WMO = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog", 48: "Rime fog",
    51: "Light drizzle", 53: "Drizzle", 55: "Dense drizzle", 56: "Freezing drizzle", 57: "Freezing drizzle",
    61: "Light rain", 63: "Moderate rain", 65: "Heavy rain", 66: "Freezing rain", 67: "Freezing rain",
    71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow grains", 80: "Light showers", 81: "Showers",
    82: "Violent showers", 85: "Snow showers", 86: "Heavy snow showers", 95: "Thunderstorm",
    96: "Thunderstorm with hail", 99: "Severe thunderstorm with hail",
}


def validate_coordinates(lat, lon) -> tuple[float, float]:
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        raise InvalidInputError("Latitude and longitude must be numbers.")
    if not -90 <= lat <= 90:
        raise InvalidInputError("Latitude must be between -90 and 90.")
    if not -180 <= lon <= 180:
        raise InvalidInputError("Longitude must be between -180 and 180.")
    return round(lat, 4), round(lon, 4)


def _request(url: str, params: dict) -> dict:
    try:
        r = requests.get(url, params=params, timeout=settings.WEATHER_TIMEOUT_SECONDS)
    except requests.Timeout:
        logger.warning("Open-Meteo timeout: %s", url)
        raise ExternalServiceError("The weather service timed out. Please try again shortly.")
    except requests.RequestException as exc:
        logger.warning("Open-Meteo connection error: %s", exc)
        raise ExternalServiceError("Could not connect to the weather service. Check your internet connection.")
    if r.status_code != 200:
        reason = ""
        try:
            reason = r.json().get("reason", "")
        except ValueError:
            pass
        logger.warning("Open-Meteo HTTP %s: %s", r.status_code, reason)
        raise ExternalServiceError(f"The weather service returned an error (HTTP {r.status_code}). {reason}".strip())
    try:
        return r.json()
    except ValueError:
        raise ExternalServiceError("The weather service returned an invalid response.")


def search_locations(name: str, count: int = 5) -> list[dict]:
    name = (name or "").strip()
    if len(name) < 2 or len(name) > 100:
        raise InvalidInputError("Enter a location name of 2-100 characters.")
    key = f"geo:{name.lower()}"
    hit = cache.get(key)
    if hit is not None:
        return hit
    data = _request(settings.OPEN_METEO_GEOCODING_URL, {"name": name, "count": count, "language": "en", "format": "json"})
    results = []
    for r in data.get("results", []) or []:
        if "latitude" in r and "longitude" in r:
            label = ", ".join(x for x in [r.get("name"), r.get("admin1"), r.get("country")] if x)
            results.append({"name": label, "latitude": r["latitude"], "longitude": r["longitude"]})
    cache.set(key, results, 24 * 3600)
    return results


def _validate_forecast(data: dict) -> None:
    cur, daily = data.get("current"), data.get("daily")
    if not isinstance(cur, dict) or not isinstance(daily, dict):
        raise ExternalServiceError("Weather response is missing current or daily data.")
    missing = [v for v in CURRENT_VARS if v not in cur] + [v for v in DAILY_VARS + ["time"] if v not in daily]
    if missing:
        raise ExternalServiceError(f"Weather response is missing fields: {', '.join(missing)}")
    n = len(daily["time"])
    if n == 0 or any(len(daily[v]) != n for v in DAILY_VARS):
        raise ExternalServiceError("Weather response has inconsistent daily data.")


def build_alerts(current: dict, days: list[dict]) -> list[dict]:
    alerts = []
    for d in days:
        rain, prob = d.get("precipitation_mm") or 0, d.get("rain_probability_pct")
        if rain >= 64.5:
            alerts.append({"level": "danger", "date": d["date"], "type": "heavy_rain",
                           "message": f"Heavy rain forecast ({rain:.0f} mm). Ensure field drainage; postpone spraying and fertilizer application."})
        elif rain >= 15.6 or (prob is not None and prob >= 70 and rain >= 5):
            alerts.append({"level": "warning", "date": d["date"], "type": "rain",
                           "message": f"Rain likely ({rain:.0f} mm, {prob if prob is not None else '?'}% chance). Plan irrigation and spraying around it."})
        if d.get("temp_max_c") is not None and d["temp_max_c"] >= 40:
            alerts.append({"level": "danger", "date": d["date"], "type": "heat",
                           "message": f"Very hot day ({d['temp_max_c']:.0f} °C). Irrigate in the early morning/evening and protect young plants and livestock."})
        if d.get("temp_min_c") is not None and d["temp_min_c"] <= 4:
            alerts.append({"level": "warning", "date": d["date"], "type": "cold",
                           "message": f"Low night temperature ({d['temp_min_c']:.0f} °C): frost risk for sensitive crops. Light irrigation in the evening can reduce frost damage."})
        if d.get("wind_max_kmh") is not None and d["wind_max_kmh"] >= 40:
            alerts.append({"level": "warning", "date": d["date"], "type": "wind",
                           "message": f"Strong winds ({d['wind_max_kmh']:.0f} km/h). Avoid spraying; support tall crops and secure structures."})
    h, t = current.get("humidity_pct"), current.get("temperature_c")
    if h is not None and t is not None and h >= 85 and 15 <= t <= 30:
        alerts.append({"level": "info", "date": None, "type": "disease_risk",
                       "message": "Warm, very humid conditions favour fungal diseases (blights, mildews, blast). Scout crops closely."})
    return alerts


def farming_suggestions(current: dict, days: list[dict]) -> list[str]:
    tips = []
    next2_rain = sum((d.get("precipitation_mm") or 0) for d in days[:2])
    week_rain = sum((d.get("precipitation_mm") or 0) for d in days)
    if next2_rain >= 10:
        tips.append(f"About {next2_rain:.0f} mm of rain is expected in the next 2 days - irrigation can likely be skipped or reduced.")
    elif week_rain < 5:
        tips.append("Little or no rain expected this week - plan irrigation based on soil moisture.")
    if (current.get("wind_kmh") or 0) <= 15 and next2_rain < 2:
        tips.append("Current wind and rain conditions are suitable for spraying (early morning or evening is best).")
    else:
        tips.append("Avoid spraying now: rain or wind can wash off or drift the spray.")
    hot = [d for d in days if (d.get("temp_max_c") or 0) >= 35]
    if hot:
        tips.append(f"{len(hot)} hot day(s) ahead (≥35 °C): consider mulching and irrigating in cooler hours.")
    dry = [d for d in days[:3] if (d.get("precipitation_mm") or 0) < 1 and (d.get("rain_probability_pct") or 0) < 30]
    if len(dry) == 3:
        tips.append("The next 3 days look dry - a good window for harvesting, drying produce or field operations.")
    et0 = [d["et0_mm"] for d in days if d.get("et0_mm") is not None]
    if et0:
        tips.append(f"Average reference evapotranspiration this week ≈ {sum(et0) / len(et0):.1f} mm/day (used by the irrigation planner).")
    return tips


def get_forecast(lat, lon, use_cache: bool = True) -> dict:
    lat, lon = validate_coordinates(lat, lon)
    key = f"wx:{lat:.2f}:{lon:.2f}"
    if use_cache:
        hit = cache.get(key)
        if hit is not None:
            return {**hit, "cached": True}
    params = {
        "latitude": lat, "longitude": lon, "current": ",".join(CURRENT_VARS), "daily": ",".join(DAILY_VARS),
        "timezone": "auto", "forecast_days": 7,
    }
    data = _request(settings.OPEN_METEO_FORECAST_URL, params)
    _validate_forecast(data)
    c = data["current"]
    current = {
        "time": c.get("time"), "temperature_c": c["temperature_2m"], "humidity_pct": c["relative_humidity_2m"],
        "precipitation_mm": c["precipitation"], "wind_kmh": c["wind_speed_10m"], "weather_code": c["weather_code"],
        "description": WMO.get(c["weather_code"], "Unknown"),
    }
    dd = data["daily"]
    days = []
    for i, day in enumerate(dd["time"]):
        days.append({
            "date": day, "weather_code": dd["weather_code"][i], "description": WMO.get(dd["weather_code"][i], "Unknown"),
            "temp_max_c": dd["temperature_2m_max"][i], "temp_min_c": dd["temperature_2m_min"][i],
            "precipitation_mm": dd["precipitation_sum"][i], "rain_probability_pct": dd["precipitation_probability_max"][i],
            "wind_max_kmh": dd["wind_speed_10m_max"][i], "et0_mm": dd["et0_fao_evapotranspiration"][i],
        })
    result = {
        "latitude": data.get("latitude", lat), "longitude": data.get("longitude", lon),
        "timezone": data.get("timezone"), "elevation_m": data.get("elevation"),
        "current": current, "daily": days, "alerts": build_alerts(current, days),
        "suggestions": farming_suggestions(current, days),
        "source": "Open-Meteo (open-meteo.com), CC BY 4.0",
        "fetched_at": datetime.now(timezone.utc).isoformat(), "cached": False,
    }
    cache.set(key, result, settings.WEATHER_CACHE_SECONDS)
    return result
