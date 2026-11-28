"""Crop market price forecasting service.

Serves recursive weekly forecasts from the model selected by
scripts/train_price_model.py. Actual (historical) and predicted prices are
returned in separate fields and are never mixed.
"""
from __future__ import annotations

import math
from datetime import date

import joblib
import numpy as np
import pandas as pd

from . import model_registry as registry
from . import price_features as pf
from .exceptions import InvalidInputError, ModelUnavailableError

MODULE = "price_forecasting"
STABLE_BAND_PCT = 3.0


def is_available() -> bool:
    d = registry.models_dir() / MODULE
    return all((d / f).exists() for f in ("model.joblib", "metadata.json", "weekly_prices.csv"))


def _load():
    d = registry.models_dir() / MODULE
    if not is_available():
        raise ModelUnavailableError("Price forecasting model is not trained yet. Run: python scripts/train_price_model.py")
    weekly = pd.read_csv(d / "weekly_prices.csv", parse_dates=["week"])
    weekly["observed"] = weekly["observed"].astype(bool)
    return {"model": joblib.load(d / "model.joblib"), "meta": registry.read_metadata(MODULE), "weekly": weekly}


def get_bundle():
    return registry.get(f"{MODULE}:model", _load)


def options() -> dict:
    b = get_bundle()
    meta = b["meta"]
    out: dict[str, list] = {}
    for s in meta["series"]:
        out.setdefault(s["commodity"], []).append(
            {"market": s["market"], "last_week": s["last_week"], "observed_weeks": s["observed_weeks"]})
    for c in out:  # most recently updated markets first, then longest history
        out[c].sort(key=lambda m: (m["last_week"], m["observed_weeks"]), reverse=True)
    return {
        "commodities": dict(sorted(out.items())),
        "max_horizon_weeks": meta["max_horizon_weeks"],
        "data_last_week": meta["data"]["last_week"],
        "unit": "Rs/quintal",
    }


def _series(weekly: pd.DataFrame, commodity: str, market: str) -> pd.DataFrame:
    g = weekly[(weekly["commodity"] == commodity) & (weekly["market"] == market)].sort_values("week")
    if g.empty:
        raise InvalidInputError(f"No price history for {commodity} in {market}.")
    return g


def trend_label(pct: float) -> str:
    if pct > STABLE_BAND_PCT:
        return "rising"
    if pct < -STABLE_BAND_PCT:
        return "falling"
    return "stable"


def forecast(commodity: str, market: str, horizon_weeks: int = 4, history_weeks: int = 104) -> dict:
    b = get_bundle()
    meta, weekly, model = b["meta"], b["weekly"], b["model"]
    max_h = int(meta["max_horizon_weeks"])
    if not 1 <= int(horizon_weeks) <= max_h:
        raise InvalidInputError(f"Forecast horizon must be between 1 and {max_h} weeks.")
    horizon_weeks = int(horizon_weeks)
    g = _series(weekly, commodity, market)
    # Use the series up to its last *observed* week.
    last_obs_idx = np.where(g["observed"].values)[0][-1]
    g = g.iloc[: last_obs_idx + 1]
    hist_lp = pf.contiguous_tail(g["price"].values)
    if len(hist_lp) < pf.MIN_HISTORY_WEEKS:
        raise InvalidInputError(
            f"Not enough recent continuous history for {commodity} in {market} (need {pf.MIN_HISTORY_WEEKS} weeks).")
    last_week = pd.Timestamp(g["week"].iloc[-1])
    last_price = float(g["price"].iloc[-1])

    path = pf.recursive_forecast(model, hist_lp, last_week, commodity, horizon_weeks)
    q_lo, q_hi = meta["interval"]["q_lo"], meta["interval"]["q_hi"]
    fc = [{"week": w.date().isoformat(), "price": round(p, 1),
           "lower": round(p * math.exp(q_lo[i]), 1), "upper": round(p * math.exp(q_hi[i]), 1)}
          for i, (w, p) in enumerate(path)]
    final = fc[-1]["price"]
    pct = (final - last_price) / last_price * 100

    obs = g[g["observed"]].tail(history_weeks)
    history = [{"week": w.date().isoformat(), "price": round(float(p), 1)} for w, p in zip(obs["week"], obs["price"])]

    # Monthly seasonal profile (actual data, whole series)
    full_obs = g[g["observed"]]
    monthly = full_obs.groupby(full_obs["week"].dt.month)["price"].median()
    seasonal = [{"month": int(m), "median_price": round(float(p), 1)} for m, p in monthly.items()]

    # Market comparison: latest actual price for the same commodity in other markets
    comp = []
    wk_c = weekly[(weekly["commodity"] == commodity) & weekly["observed"]]
    for mkt, gm in wk_c.groupby("market"):
        row = gm.sort_values("week").iloc[-1]
        comp.append({"market": mkt, "week": row["week"].date().isoformat(), "price": round(float(row["price"]), 1),
                     "is_selected": mkt == market})
    comp.sort(key=lambda r: -r["price"])

    yoy = None
    if len(hist_lp) >= 53:
        yoy = round((math.exp(hist_lp[-1] - hist_lp[-53]) - 1) * 100, 1)
    recent_change = round((math.exp(hist_lp[-1] - hist_lp[-5]) - 1) * 100, 1) if len(hist_lp) >= 5 else None
    staleness_days = (date.today() - last_week.date()).days
    h_eval = meta["test_by_horizon"].get(str(horizon_weeks), {})

    warnings = []
    if staleness_days > 21:
        warnings.append(f"The latest available market data is from the week of {last_week.date().isoformat()} "
                        f"({staleness_days} days ago). Forecast weeks start after that date, not from today.")
    if not meta.get("selected_beats_naive_on_validation", True):
        warnings.append("On validation data the model did not beat a simple 'no change' baseline.")

    return {
        "commodity": commodity,
        "market": market,
        "unit": "Rs/quintal",
        "horizon_weeks": horizon_weeks,
        "last_actual": {"week": last_week.date().isoformat(), "price": round(last_price, 1)},
        "history": history,
        "forecast": fc,
        "predicted_price": final,
        "trend": trend_label(pct),
        "trend_pct": round(pct, 2),
        "recent_4_week_change_pct": recent_change,
        "year_on_year_change_pct": yoy,
        "seasonal_profile": seasonal,
        "market_comparison": comp,
        "season_of_forecast": pf.season_of_month(pd.Timestamp(fc[-1]["week"]).month),
        "model": {
            "name": meta["model_name"], "version": meta["version"],
            "test_mae_this_horizon": h_eval.get("model", {}).get("mae"),
            "test_mape_pct_this_horizon": h_eval.get("model", {}).get("mape_pct"),
            "naive_mae_this_horizon": h_eval.get("naive", {}).get("mae"),
            "interval_80_coverage_on_test": h_eval.get("interval_80_coverage"),
        },
        "interval_definition": "80% empirical prediction interval from validation errors at each horizon.",
        "warnings": warnings,
        "disclaimer": "Forecasts are statistical estimates from historical AGMARKNET data and are not a guarantee "
                      "of future market prices. Market arrivals, policy (MSP), weather and demand can change prices.",
    }
