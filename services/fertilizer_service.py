"""Transparent rule-based fertilizer advisory engine.

Every decision is traceable to ``knowledge/fertilizer_rules.json``. The engine
classifies soil N/P/K against soil-test ratings, combines the result with the
crop's relative nutrient demand to obtain a qualitative need level, and maps
needs to fertilizer *categories*. It intentionally produces no doses.

Extension point: ``FertilizerEngine`` can be swapped for a trained model by
implementing the same ``recommend`` signature.
"""
from __future__ import annotations

import json
from functools import lru_cache

from django.conf import settings

from .exceptions import InvalidInputError

NUTRIENTS = ["nitrogen", "phosphorus", "potassium"]
NEED_ORDER = {"high": 3, "moderate": 2, "low": 1, "maintenance": 0}


@lru_cache(maxsize=1)
def rules() -> dict:
    return json.loads((settings.KNOWLEDGE_DIR / "fertilizer_rules.json").read_text(encoding="utf-8"))


def crop_choices() -> list[tuple[str, str]]:
    return [(k, v["label"]) for k, v in rules()["crops"].items()]


def stage_choices() -> list[tuple[str, str]]:
    return [(k, v["label"]) for k, v in rules()["growth_stages"].items()]


def soil_status(nutrient: str, value: float) -> str:
    r = rules()["soil_ratings"][nutrient]
    if value < r["low_below"]:
        return "low"
    if value > r["high_above"]:
        return "high"
    return "medium"


def ph_class(ph: float) -> dict:
    for c in rules()["ph_classes"]:
        if ph < c["below"]:
            return c
    return rules()["ph_classes"][-1]


class FertilizerEngine:
    def recommend(self, crop: str, growth_stage: str, nitrogen: float, phosphorus: float, potassium: float,
                  ph: float, soil_type: str = "") -> dict:
        R = rules()
        crop = (crop or "").lower()
        if crop not in R["crops"]:
            raise InvalidInputError(f"Unsupported crop '{crop}'. Choose one of: {', '.join(R['crops'])}.")
        if growth_stage not in R["growth_stages"]:
            raise InvalidInputError(f"Unsupported growth stage '{growth_stage}'.")
        values = {"nitrogen": nitrogen, "phosphorus": phosphorus, "potassium": potassium, "ph": ph}
        for k, (lo, hi) in R["input_bounds"].items():
            if not lo <= float(values[k]) <= hi:
                raise InvalidInputError(f"{k} must be between {lo} and {hi}.")

        cfg, stage = R["crops"][crop], R["growth_stages"][growth_stage]
        assessment, needs = [], {}
        for n in NUTRIENTS:
            status = soil_status(n, float(values[n]))
            demand = cfg["demand"][n]
            need = R["demand_matrix"][demand][status]
            reason = f"Soil {n} is {status}; {cfg['label']} has {demand} {n} demand"
            if n == "nitrogen" and cfg.get("legume"):
                need = "low" if need in ("moderate", "high") else need
                reason += " (legume: biological N fixation covers much of the need; a small starter dose may be advised locally)"
            needs[n] = need
            rating = R["soil_ratings"][n]
            assessment.append({
                "nutrient": n, "value": float(values[n]), "unit": rating["unit"], "status": status,
                "deficient": status == "low", "crop_demand": demand, "need": need,
                "rating_thresholds": {"low_below": rating["low_below"], "high_above": rating["high_above"]},
                "reason": reason + ".",
            })

        cats = R["fertilizer_categories"]
        categories = []
        for n in sorted(NUTRIENTS, key=lambda x: -NEED_ORDER[needs[x]]):
            if needs[n] in ("high", "moderate"):
                timing = "emphasised at this stage" if n in stage["focus"] else "follow the stage-wise split advised locally"
                categories.append({**cats[n], "nutrient": n, "priority": needs[n], "timing": timing})
        if sum(needs[n] in ("high", "moderate") for n in NUTRIENTS) >= 2:
            categories.append({**cats["complex"], "nutrient": "multiple", "priority": "option",
                               "timing": "can replace separate straight fertilizers when several nutrients are needed"})
        categories.append({**cats["organic"], "nutrient": "organic matter", "priority": "always",
                           "timing": "best incorporated before sowing"})
        bio = dict(cats["bio"])
        if cfg.get("legume"):
            bio["examples"] = [e for e in bio["examples"] if "Rhizobium" in e or "PSB" in e]
        else:
            bio["examples"] = [e for e in bio["examples"] if "Rhizobium" not in e]
        categories.append({**bio, "nutrient": "biological", "priority": "recommended", "timing": "seed / soil treatment"})

        phc = ph_class(float(ph))
        soil_tips = []
        if soil_type and soil_type in R["soil_types"]:
            soil_tips.append(R["soil_types"][soil_type])
        soil_tips.append(phc["advice"])
        if cfg.get("note"):
            soil_tips.append(cfg["note"])

        deficient = [a["nutrient"] for a in assessment if a["deficient"]]
        general = [
            stage["advice"],
            "Get soil tested every 2-3 years (Soil Health Card) and base quantities on the report.",
            "Apply fertilizers in moist soil, avoid application just before heavy rain, and keep away from water bodies.",
            "Balanced use of N, P, K with organic manures maintains long-term soil health.",
        ]
        summary = (
            f"For {cfg['label']} at the {stage['label'].lower()} stage: "
            + (f"soil is deficient in {', '.join(deficient)}. " if deficient else "no major N/P/K deficiency detected. ")
            + f"Highest priority: {max(NUTRIENTS, key=lambda x: NEED_ORDER[needs[x]])} "
              f"({needs[max(NUTRIENTS, key=lambda x: NEED_ORDER[needs[x]])]} need). Soil pH is {phc['label']}."
        )
        return {
            "crop": crop, "crop_label": cfg["label"], "growth_stage": growth_stage, "growth_stage_label": stage["label"],
            "soil_type": soil_type, "summary": summary, "nutrient_assessment": assessment,
            "requirement_summary": needs, "ph": {"value": float(ph), "class": phc["label"], "advice": phc["advice"]},
            "fertilizer_categories": categories, "soil_improvement": soil_tips, "general_recommendations": general,
            "doses_provided": False, "rules_version": R["_meta"]["version"], "disclaimer": R["_meta"]["disclaimer"],
        }


engine = FertilizerEngine()


def recommend(**kwargs) -> dict:
    return engine.recommend(**kwargs)
