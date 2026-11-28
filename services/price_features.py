"""Shared data preparation + model wrappers for crop price forecasting.

Used by both ``scripts/train_price_model.py`` and the Django price service so
that training and inference compute identical features. No Django imports.

Modelling approach
------------------
Raw AGMARKNET daily mandi records are aggregated into weekly (Monday-start)
median modal prices per (commodity, market). Models predict the next week's
log-return  r_t = log(p_t) - log(p_{t-1})  from information available up to
week t-1 (lagged returns, deviation from moving averages, volatility,
year-on-year change, week-of-year seasonality, cropping season and
commodity). Multi-week forecasts are produced recursively.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

COMMODITY_MAP = {
    "Paddy(Dhan)(Common)": "Paddy",
    "Paddy(Common)": "Paddy",
    "Wheat": "Wheat",
    "Maize": "Maize",
    "Soyabean": "Soyabean",
    "Bengal Gram(Gram)(Whole)": "Bengal Gram",
    "Arhar (Tur/Red Gram)(Whole)": "Arhar (Tur)",
    "Mustard": "Mustard",
    "Potato": "Potato",
    "Onion": "Onion",
    "Tomato": "Tomato",
    "Brinjal": "Brinjal",
    "Cabbage": "Cabbage",
}
COMMODITIES = sorted(set(COMMODITY_MAP.values()))
SEASONS = ["kharif", "rabi", "zaid"]
MIN_HISTORY_WEEKS = 14
SEQ_LEN = 26
MAX_INTERP_GAP = 4


def season_of_month(month: int) -> str:
    """Indian cropping seasons: Kharif Jun-Oct, Rabi Nov-Mar, Zaid Apr-May."""
    if 6 <= month <= 10:
        return "kharif"
    if month in (4, 5):
        return "zaid"
    return "rabi"


# ---------------------------------------------------------------------------
# Raw data -> weekly series
# ---------------------------------------------------------------------------
def load_raw_agmarknet(raw_dir: Path) -> pd.DataFrame:
    files = sorted(Path(raw_dir).glob("*.csv"))
    if not files:
        raise FileNotFoundError(f"No AGMARKNET CSV files in {raw_dir}")
    df = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
    required = {"Arrival_Date", "Commodity", "Market", "Modal_Price", "Min_Price", "Max_Price"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"AGMARKNET files are missing columns: {sorted(missing)}")
    return df


def normalise_market(names: pd.Series) -> pd.Series:
    return (names.astype(str).str.strip()
            .str.replace(r"\s+APMC$", "", regex=True)
            .str.replace(r"\s+", " ", regex=True))


def clean_records(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    stats = {"raw_rows": int(len(df))}
    df = df[df["Commodity"].isin(COMMODITY_MAP)].copy()
    stats["rows_selected_commodities"] = int(len(df))
    df["date"] = pd.to_datetime(df["Arrival_Date"], dayfirst=True, errors="coerce")
    for c in ["Modal_Price", "Min_Price", "Max_Price"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.dropna(subset=["date", "Modal_Price"])
    df = df[df["Modal_Price"] > 0]
    # Modal must lie in [min, max] when those are recorded.
    ok_band = (df["Min_Price"].isna() | (df["Modal_Price"] >= df["Min_Price"] * 0.999)) & (
        df["Max_Price"].isna() | (df["Modal_Price"] <= df["Max_Price"] * 1.001)
    )
    stats["rows_modal_outside_min_max"] = int((~ok_band).sum())
    df = df[ok_band]
    df["commodity"] = df["Commodity"].map(COMMODITY_MAP)
    # AGMARKNET 2.0 (from Nov 2025) renamed markets, e.g. "Durg" -> "Durg APMC"; unify them.
    df["market"] = normalise_market(df["Market"])
    # Robust outlier removal on log price per commodity-market (|robust z| > 5).
    lp = np.log(df["Modal_Price"])
    grp = lp.groupby([df["commodity"], df["market"]])
    med = grp.transform("median")
    mad = grp.transform(lambda s: np.median(np.abs(s - np.median(s)))).replace(0, np.nan)
    rz = (lp - med) / (1.4826 * mad)
    outlier = rz.abs() > 5
    stats["rows_outliers_removed"] = int(outlier.sum())
    df = df[~outlier.fillna(False)]
    df = df.drop_duplicates(subset=["commodity", "market", "date", "Modal_Price"])
    stats["rows_clean"] = int(len(df))
    return df[["date", "commodity", "market", "Modal_Price"]], stats


def to_weekly(df: pd.DataFrame, min_weeks: int = 104) -> tuple[pd.DataFrame, dict]:
    """Weekly (Monday) median modal price; short gaps interpolated in log space."""
    df = df.copy()
    df["week"] = df["date"].dt.to_period("W-SUN").dt.start_time
    wk = df.groupby(["commodity", "market", "week"], as_index=False).agg(
        price=("Modal_Price", "median"), n_obs=("Modal_Price", "size")
    )
    out = []
    kept, dropped = 0, 0
    for (com, mkt), g in wk.groupby(["commodity", "market"]):
        if len(g) < min_weeks:
            dropped += 1
            continue
        s = g.set_index("week")["price"].sort_index()
        idx = pd.date_range(s.index.min(), s.index.max(), freq="W-MON")
        s = s.reindex(idx)
        observed = s.notna()
        ls = np.log(s).interpolate(limit=MAX_INTERP_GAP, limit_area="inside")
        frame = pd.DataFrame(
            {"commodity": com, "market": mkt, "week": idx, "price": np.exp(ls.values), "observed": observed.values}
        )
        out.append(frame)
        kept += 1
    weekly = pd.concat(out, ignore_index=True) if out else pd.DataFrame(
        columns=["commodity", "market", "week", "price", "observed"])
    return weekly, {"series_kept": kept, "series_dropped_short": dropped, "weekly_rows": int(len(weekly))}


# ---------------------------------------------------------------------------
# Features
# ---------------------------------------------------------------------------
TAB_FEATURES = (
    [f"r_lag{i}" for i in range(1, 5)]
    + ["dev_ma4", "dev_ma13", "dev_ma52", "vol13", "yoy", "has_yoy", "woy_sin", "woy_cos"]
    + [f"season_{s}" for s in SEASONS]
    + [f"com_{c}" for c in COMMODITIES]
)


def tabular_features(logp: np.ndarray, target_week: pd.Timestamp, commodity: str) -> np.ndarray | None:
    """Features for predicting week ``target_week`` given log prices up to the week before.

    ``logp`` is the contiguous weekly log-price history ending at t-1 (no NaN).
    """
    n = len(logp)
    if n < MIN_HISTORY_WEEKS:
        return None
    r = np.diff(logp)
    last = logp[-1]
    feats = [r[-i] if len(r) >= i else 0.0 for i in range(1, 5)]
    feats.append(last - logp[-4:].mean())
    feats.append(last - logp[-13:].mean())
    feats.append(last - logp[-52:].mean())
    feats.append(float(np.std(r[-13:])) if len(r) >= 2 else 0.0)
    if n >= 53:
        feats += [last - logp[-53], 1.0]
    else:
        feats += [0.0, 0.0]
    woy = target_week.isocalendar()[1]
    ang = 2 * math.pi * (woy - 1) / 52.0
    feats += [math.sin(ang), math.cos(ang)]
    s = season_of_month(target_week.month)
    feats += [1.0 if s == x else 0.0 for x in SEASONS]
    feats += [1.0 if commodity == c else 0.0 for c in COMMODITIES]
    return np.asarray(feats, dtype=np.float32)


def sequence_features(logp: np.ndarray, target_week: pd.Timestamp, commodity: str) -> tuple[np.ndarray, np.ndarray] | None:
    """(seq[SEQ_LEN, 2], static[...]) for the LSTM. seq = [return, deviation from 13w mean]."""
    if len(logp) < MIN_HISTORY_WEEKS:
        return None
    r = np.concatenate([[0.0], np.diff(logp)])
    ma = pd.Series(logp).rolling(13, min_periods=1).mean().values
    dev = logp - ma
    seq = np.stack([r, dev], axis=1)[-SEQ_LEN:]
    if len(seq) < SEQ_LEN:
        seq = np.vstack([np.zeros((SEQ_LEN - len(seq), 2)), seq])
    tab = tabular_features(logp, target_week, commodity)
    static = tab[TAB_FEATURES.index("woy_sin"):]  # seasonality + season + commodity
    return seq.astype(np.float32), static.astype(np.float32)


def contiguous_tail(prices: np.ndarray) -> np.ndarray:
    """Return the trailing run of non-NaN log prices."""
    lp = np.log(prices)
    if np.isnan(lp[-1]):
        return np.array([])
    nan_idx = np.where(np.isnan(lp))[0]
    start = nan_idx[-1] + 1 if len(nan_idx) else 0
    return lp[start:]


def build_supervised(weekly: pd.DataFrame, with_sequences: bool = False) -> pd.DataFrame:
    """One row per (series, week t) with features from <= t-1 and target r_t."""
    rows = []
    for (com, mkt), g in weekly.groupby(["commodity", "market"]):
        g = g.sort_values("week")
        lp_all = np.log(g["price"].values)
        weeks = g["week"].values
        observed = g["observed"].values
        run_start = 0
        for t in range(1, len(g)):
            if np.isnan(lp_all[t - 1]):
                run_start = t
                continue
            if np.isnan(lp_all[t]) or not observed[t]:
                continue  # only train/evaluate on observed target weeks
            hist = lp_all[run_start:t]
            if len(hist) < MIN_HISTORY_WEEKS:
                continue
            tw = pd.Timestamp(weeks[t])
            x = tabular_features(hist, tw, com)
            row = {"commodity": com, "market": mkt, "week": tw, "y": lp_all[t] - hist[-1],
                   "last_logp": hist[-1], "x": x}
            if with_sequences:
                row["seq"], row["static"] = sequence_features(hist, tw, com)
            rows.append(row)
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Model wrappers (pickle-able; imported by the Django service)
# ---------------------------------------------------------------------------
@dataclass
class TabularReturnModel:
    name: str
    estimator: object
    kind: str = "tabular"

    def predict_returns(self, contexts: list[tuple[np.ndarray, pd.Timestamp, str]]) -> np.ndarray:
        X = np.stack([tabular_features(lp, w, c) for lp, w, c in contexts])
        return np.asarray(self.estimator.predict(X), dtype=float)


@dataclass
class LSTMReturnModel:
    name: str
    state_dict: dict
    static_dim: int
    hidden: int = 32
    y_scale: float = 1.0
    kind: str = "lstm"
    _net: object = field(default=None, repr=False, compare=False)

    def __getstate__(self):
        d = self.__dict__.copy()
        d["_net"] = None
        return d

    def net(self):
        if self._net is None:
            import torch

            net = build_lstm(self.static_dim, self.hidden)
            net.load_state_dict({k: torch.as_tensor(v) for k, v in self.state_dict.items()})
            net.eval()
            self._net = net
        return self._net

    def predict_returns(self, contexts):
        import torch

        seqs, stats = zip(*[sequence_features(lp, w, c) for lp, w, c in contexts])
        with torch.no_grad():
            out = self.net()(torch.from_numpy(np.stack(seqs)), torch.from_numpy(np.stack(stats)))
        return out.numpy().astype(float) * self.y_scale


def build_lstm(static_dim: int, hidden: int = 32):
    import torch
    from torch import nn

    class PriceLSTM(nn.Module):
        def __init__(self):
            super().__init__()
            self.lstm = nn.LSTM(input_size=2, hidden_size=hidden, num_layers=1, batch_first=True)
            self.head = nn.Sequential(nn.Linear(hidden + static_dim, 32), nn.ReLU(), nn.Linear(32, 1))

        def forward(self, seq, static):
            _, (h, _) = self.lstm(seq)
            return self.head(torch.cat([h[-1], static], dim=1)).squeeze(1)

    return PriceLSTM()


def recursive_forecast(model, logp_hist: np.ndarray, last_week: pd.Timestamp, commodity: str, horizon: int) -> list[tuple[pd.Timestamp, float]]:
    """Forecast ``horizon`` weeks after ``last_week``. Returns [(week, price)]."""
    lp = list(logp_hist)
    out = []
    week = pd.Timestamp(last_week)
    for _ in range(horizon):
        week = week + pd.Timedelta(weeks=1)
        r = float(model.predict_returns([(np.asarray(lp), week, commodity)])[0])
        r = float(np.clip(r, -0.5, 0.5))
        lp.append(lp[-1] + r)
        out.append((week, float(math.exp(lp[-1]))))
    return out


def batch_recursive_forecast(model, origins: list[tuple[np.ndarray, pd.Timestamp, str]], horizon: int) -> np.ndarray:
    """Vectorised recursive forecasts for many origins. Returns log prices [n, horizon]."""
    paths = [list(lp) for lp, _, _ in origins]
    weeks = [pd.Timestamp(w) for _, w, _ in origins]
    coms = [c for _, _, c in origins]
    res = np.zeros((len(origins), horizon))
    for h in range(horizon):
        ctx = [(np.asarray(paths[i]), weeks[i] + pd.Timedelta(weeks=h + 1), coms[i]) for i in range(len(paths))]
        r = np.clip(model.predict_returns(ctx), -0.5, 0.5)
        for i in range(len(paths)):
            paths[i].append(paths[i][-1] + r[i])
            res[i, h] = paths[i][-1]
    return res
