import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from apps.price_forecasting.models import PriceForecast
from services import price_features as pf
from services import price_service

pytestmark = pytest.mark.django_db
needs_model = pytest.mark.skipif(not price_service.is_available(), reason="price model not trained")


def _raw(n_days=900, commodity="Tomato", market="TestMandi", seed=0):
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2018-01-01", periods=n_days, freq="D")
    price = 1500 * np.exp(np.cumsum(rng.normal(0, 0.01, n_days)))
    return pd.DataFrame({"Arrival_Date": dates.strftime("%d/%m/%Y"), "Commodity": commodity, "Market": market,
                         "Modal_Price": price.round(), "Min_Price": (price * 0.9).round(), "Max_Price": (price * 1.1).round()})


class TestFeatureEngineering:
    def test_season_mapping(self):
        assert pf.season_of_month(7) == "kharif"
        assert pf.season_of_month(12) == "rabi" and pf.season_of_month(2) == "rabi"
        assert pf.season_of_month(5) == "zaid"

    def test_cleaning_drops_invalid_rows(self):
        df = _raw(60)
        df.loc[0, "Modal_Price"] = 0
        df.loc[1, "Modal_Price"] = df.loc[1, "Max_Price"] * 3  # outside [min, max]
        df.loc[2, "Arrival_Date"] = "not a date"
        df.loc[3, "Commodity"] = "Unknown crop"
        clean, stats = pf.clean_records(df)
        assert len(clean) == 56 and stats["rows_modal_outside_min_max"] == 1

    def test_market_names_unified_across_agmarknet_versions(self):
        s = pd.Series(["Durg", "Durg APMC", " Raipur  APMC ", "Ambagarh Chowki APMC"])
        assert pf.normalise_market(s).tolist() == ["Durg", "Durg", "Raipur", "Ambagarh Chowki"]

    def test_weekly_aggregation_is_monday_indexed_and_continuous(self):
        clean, _ = pf.clean_records(_raw(900))
        weekly, stats = pf.to_weekly(clean, min_weeks=52)
        assert stats["series_kept"] == 1
        assert (weekly["week"].dt.dayofweek == 0).all()
        assert weekly["week"].diff().dropna().eq(pd.Timedelta(weeks=1)).all()

    def test_features_use_only_past_data(self):
        """Changing prices at or after week t must not change the features used to predict week t."""
        lp = np.log(np.linspace(1000, 2000, 80))
        week = pd.Timestamp("2024-03-04")
        x1 = pf.tabular_features(lp[:60], week, "Tomato")
        lp2 = lp.copy()
        lp2[60:] += 5.0  # perturb the "future"
        x2 = pf.tabular_features(lp2[:60], week, "Tomato")
        np.testing.assert_array_equal(x1, x2)
        assert len(x1) == len(pf.TAB_FEATURES)

    def test_supervised_targets_align_with_next_week(self):
        clean, _ = pf.clean_records(_raw(900))
        weekly, _ = pf.to_weekly(clean, min_weeks=52)
        sup = pf.build_supervised(weekly)
        row = sup.iloc[10]
        g = weekly.set_index("week")
        prev = g.loc[row["week"] - pd.Timedelta(weeks=1), "price"]
        assert np.isclose(row["last_logp"], np.log(prev))
        assert np.isclose(row["last_logp"] + row["y"], np.log(g.loc[row["week"], "price"]))

    def test_training_split_is_chronological(self):
        path = Path(__file__).resolve().parents[1] / "scripts" / "train_price_model.py"
        spec = importlib.util.spec_from_file_location("train_price_model", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        assert mod.TRAIN_END < mod.VALID_END
        m = mod.metrics(np.array([100.0, 200.0]), np.array([110.0, 190.0]))
        assert m["mae"] == 10 and m["rmse"] == 10 and abs(m["mape_pct"] - 7.5) < 1e-9

    def test_trend_label(self):
        assert price_service.trend_label(5) == "rising"
        assert price_service.trend_label(-5) == "falling"
        assert price_service.trend_label(1) == "stable"


@needs_model
class TestForecastAPI:
    def _first_series(self):
        opts = price_service.options()["commodities"]
        com = next(iter(opts))
        return com, opts[com][0]["market"]

    def test_options(self, api):
        d = api.get("/api/price/options/").json()["data"]
        assert d["commodities"] and d["unit"] == "Rs/quintal"

    def test_forecast_separates_actual_and_predicted(self, api, user):
        com, mkt = self._first_series()
        r = api.post("/api/price/forecast/", {"commodity": com, "market": mkt, "horizon_weeks": 4}, format="json")
        assert r.status_code == 201, r.json()
        d = r.json()["data"]
        assert len(d["forecast"]) == 4 and d["history"]
        last_hist = max(h["week"] for h in d["history"])
        assert all(f["week"] > last_hist for f in d["forecast"])  # predictions strictly after actual data
        assert all(f["lower"] <= f["price"] <= f["upper"] for f in d["forecast"])
        assert d["trend"] in {"rising", "falling", "stable"} and d["market_comparison"]
        assert "not a guarantee" in d["disclaimer"]
        assert PriceForecast.objects.filter(user=user).count() == 1

    def test_forecast_without_saving(self, api):
        com, mkt = self._first_series()
        r = api.post("/api/price/forecast/", {"commodity": com, "market": mkt, "horizon_weeks": 2, "save": False}, format="json")
        assert r.status_code == 200 and r.json()["data"]["record_id"] is None

    @pytest.mark.parametrize("payload", [{"horizon_weeks": 0}, {"horizon_weeks": 13}, {"market": "Nowhere"}, {"commodity": "Gold"}])
    def test_invalid_requests(self, api, payload):
        com, mkt = self._first_series()
        body = {"commodity": com, "market": mkt, "horizon_weeks": 4, **payload}
        assert api.post("/api/price/forecast/", body, format="json").status_code == 400

    def test_model_info_has_time_split_and_baseline(self, api):
        d = api.get("/api/price/model/").json()["data"]
        assert d["split"]["train_end_exclusive"] < d["split"]["valid_end_exclusive"]
        assert "NaiveNoChange" in d["comparison"] and "LSTM" in d["comparison"]
        assert {"mae", "rmse", "mape_pct"} <= set(d["test_one_step"])


def test_missing_price_model_returns_503(api, no_models):
    r = api.get("/api/price/options/")
    assert r.status_code == 503 and r.json()["error"]["code"] == "model_not_available"
