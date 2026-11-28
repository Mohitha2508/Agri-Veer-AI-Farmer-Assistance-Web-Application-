"""Rule-based smart irrigation advisory (FAO-56 style water balance).

Steps
-----
1. Reference evapotranspiration ET0 (mm/day): taken from the weather service
   (Open-Meteo FAO-56 ET0) when supplied, otherwise estimated with the FAO-24
   Blaney-Criddle approximation ET0 = p * (0.46 * T + 8).
2. Crop evapotranspiration ETc = Kc(stage) * ET0.
3. Soil water status from the measured volumetric moisture vs. the soil's
   field capacity (FC) and wilting point (WP) in the active root zone.
4. Compare depletion with the crop's allowable depletion fraction p and the
   expected effective rainfall over the planning window.

Extension point: ``SoilMoistureSource`` lets an IoT soil-moisture sensor feed
readings instead of manual input (see README "Future enhancements").
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol

from django.conf import settings

from .exceptions import InvalidInputError

LITRES_PER_MM_PER_ACRE = 4046.86  # 1 mm of water over 1 acre


@lru_cache(maxsize=1)
def rules() -> dict:
    return json.loads((settings.KNOWLEDGE_DIR / "irrigation_rules.json").read_text(encoding="utf-8"))


def crop_choices():
    return [(k, v["label"]) for k, v in rules()["crops"].items()]


def soil_choices():
    return [(k, v["label"]) for k, v in rules()["soils"].items()]


def stage_choices():
    return [(k, v["label"]) for k, v in rules()["stages"].items()]


class SoilMoistureSource(Protocol):
    """Future IoT integration: return the latest volumetric soil moisture (%)."""

    def latest_moisture(self, farmer_id: int, field_id: str | None = None) -> float | None: ...


@dataclass
class ManualMoisture:
    value: float

    def latest_moisture(self, farmer_id: int, field_id: str | None = None) -> float:
        return self.value


def blaney_criddle_et0(temp_c: float) -> float:
    p = rules()["blaney_criddle_p"]
    return max(0.0, p * (0.46 * temp_c + 8))


def recommend(crop: str, soil_type: str, growth_stage: str, soil_moisture: float, temperature: float,
              rainfall_forecast_mm: float, et0_mm: float | None = None, area_acres: float | None = None) -> dict:
    R = rules()
    if crop not in R["crops"]:
        raise InvalidInputError(f"Unsupported crop '{crop}'.")
    if soil_type not in R["soils"]:
        raise InvalidInputError(f"Unsupported soil type '{soil_type}'.")
    if growth_stage not in R["stages"]:
        raise InvalidInputError(f"Unsupported growth stage '{growth_stage}'.")
    if not 0 <= soil_moisture <= 100:
        raise InvalidInputError("Soil moisture must be between 0 and 100 %.")
    if not -10 <= temperature <= 55:
        raise InvalidInputError("Temperature must be between -10 and 55 °C.")
    if not 0 <= rainfall_forecast_mm <= 1000:
        raise InvalidInputError("Rainfall forecast must be between 0 and 1000 mm.")
    if et0_mm is not None and not 0 <= et0_mm <= 20:
        raise InvalidInputError("ET0 must be between 0 and 20 mm/day.")
    if area_acres is not None and not 0 < area_acres <= 10000:
        raise InvalidInputError("Area must be between 0 and 10000 acres.")

    c, s, st = R["crops"][crop], R["soils"][soil_type], R["stages"][growth_stage]
    days = R["planning_days"]
    kc = (c["kc"]["ini"] + c["kc"]["mid"]) / 2 if st["kc"] == "dev" else c["kc"][st["kc"]]
    et0_source = "weather service (FAO-56 Penman-Monteith via Open-Meteo)" if et0_mm is not None else \
        "Blaney-Criddle estimate from temperature"
    et0 = et0_mm if et0_mm is not None else blaney_criddle_et0(temperature)
    etc = kc * et0

    fc, wp = s["field_capacity"], s["wilting_point"]
    root_mm = max(150.0, c["root_depth_m"] * 1000 * st["root_fraction"])
    taw = (fc - wp) / 100 * root_mm  # total available water (mm)
    raw = c["p"] * taw  # readily available water (mm)
    theta = min(soil_moisture, fc + 15)
    depletion = max(0.0, (fc - theta) / 100 * root_mm)
    avail_frac = max(0.0, min(1.0, (theta - wp) / (fc - wp))) if fc > wp else 0.0

    rain = rainfall_forecast_mm
    eff_rain = R["effective_rain_fraction"] * rain if rain >= R["min_effective_rain_mm"] else 0.0
    demand_window = etc * days
    projected_depletion = max(0.0, depletion + demand_window - eff_rain)
    reasons = [
        f"Crop water use (ETc) ≈ {etc:.1f} mm/day (Kc {kc:.2f} × ET0 {et0:.1f} mm/day).",
        f"Soil moisture {soil_moisture:g}% vs field capacity {fc}% and wilting point {wp}% for {s['label'].lower()} soil "
        f"→ about {avail_frac:.0%} of plant-available water remains in the ~{root_mm / 10:.0f} cm root zone.",
    ]
    if rain:
        reasons.append(f"Forecast rain {rain:g} mm over {days} days, of which ~{eff_rain:.1f} mm is assumed effective.")

    if c.get("ponded"):
        # Paddy: keep soil saturated / shallow standing water during most stages.
        if growth_stage == "maturity":
            priority, action = "low", "Stop irrigation about 1-2 weeks before harvest to allow the field to dry."
        elif theta < fc:
            priority = "high" if st["critical"] or theta < (fc + wp) / 2 else "medium"
            action = "Irrigate to restore saturated soil / 2-5 cm standing water (alternate wetting and drying is acceptable outside flowering)."
        else:
            priority, action = "low", "Soil is saturated; maintain the current water level."
        refill = max(0.0, (fc - theta) / 100 * root_mm) + (50 if theta < fc and growth_stage != "maturity" else 0)
        net = max(0.0, refill - eff_rain)
        if rain and eff_rain >= refill and priority != "low":
            priority, action = "low", "Rain expected to cover the requirement; delay irrigation and monitor water level."
    else:
        if theta <= wp + 0.25 * (fc - wp):
            priority = "high"
            action = "Soil is close to wilting point - irrigate as soon as possible."
        elif depletion >= raw:
            if eff_rain >= depletion:
                priority, action = "low", "Irrigation can be delayed: the forecast rain should refill the root zone."
            else:
                priority = "high" if st["critical"] else "medium"
                action = "Irrigate now: soil water has dropped below the crop's stress threshold."
        elif projected_depletion >= raw:
            priority, action = "medium", f"Plan irrigation within the next {days} days unless significant rain falls."
        else:
            priority, action = "low", "No irrigation needed now; soil moisture is adequate."
        net = 0.0 if priority == "low" else max(0.0, depletion + etc * 1 - eff_rain)

    if st["critical"] and priority != "low":
        reasons.append(f"{st['label']} is a moisture-sensitive stage; water stress now can reduce yield.")
    if temperature >= 35:
        reasons.append("High temperature increases evaporation: irrigate early morning or evening.")

    gross = {m: round(net / e, 1) for m, e in R["application_efficiency"].items()}
    water = {
        "net_irrigation_mm": round(net, 1),
        "gross_irrigation_mm_by_method": gross,
        "litres_per_acre_net": round(net * LITRES_PER_MM_PER_ACRE),
        "etc_mm_per_day": round(etc, 2),
        "et0_mm_per_day": round(et0, 2),
        "et0_source": et0_source,
    }
    if area_acres:
        water["total_litres_net_for_area"] = round(net * LITRES_PER_MM_PER_ACRE * area_acres)
        water["area_acres"] = area_acres
    return {
        "crop": crop, "crop_label": c["label"], "soil_type": soil_type, "growth_stage": growth_stage,
        "priority": priority, "recommendation": action, "explanation": reasons,
        "water_requirement": water,
        "rainfall_adjustment": {"forecast_mm": rain, "effective_mm": round(eff_rain, 1),
                                "rule": f"{R['effective_rain_fraction']:.0%} of forecast rain ≥ {R['min_effective_rain_mm']} mm counted as effective"},
        "soil_water": {"field_capacity_pct": fc, "wilting_point_pct": wp, "available_fraction": round(avail_frac, 3),
                       "root_zone_cm": round(root_mm / 10), "depletion_mm": round(depletion, 1),
                       "allowable_depletion_mm": round(raw, 1)},
        "tips": [
            "Prefer drip or sprinkler irrigation where possible to save water.",
            "Check soil moisture by hand or sensor at root depth before each irrigation.",
            "Avoid irrigating just before forecast heavy rain to prevent waterlogging and nutrient loss.",
        ],
        "rules_version": R["_meta"]["version"],
        "disclaimer": R["_meta"]["disclaimer"],
    }
