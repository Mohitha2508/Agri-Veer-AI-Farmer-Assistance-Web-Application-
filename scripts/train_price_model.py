"""Train, compare and persist the crop price forecasting model.

Data: AGMARKNET daily mandi records -> weekly median modal price per
(commodity, market). See services/price_features.py for the feature design.

Time-based split (no random shuffling):
    train  : weeks <  2023-01-02
    valid  : 2023-01-02 <= week < 2024-07-01
    test   : week >= 2024-07-01

Candidates: naive no-change baseline, Linear Regression, Random Forest
Regressor, XGBoost Regressor and an LSTM. Selection = lowest mean validation
MAE (Rs/quintal) of recursive forecasts over 1-12 week horizons, because the
app forecasts several weeks ahead. The selected model is refit on train+valid and
evaluated once on test (one-step and recursive 1-12 week horizons).
Prediction intervals come from validation residual quantiles per horizon;
their empirical coverage on the test period is reported.

Usage:
    python scripts/train_price_model.py [--raw-dir datasets/market_prices/raw] [--epochs 30]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from services import price_features as pf  # noqa: E402

OUT = ROOT / "ml_models" / "price_forecasting"
TRAIN_END = pd.Timestamp("2023-01-02")
VALID_END = pd.Timestamp("2024-07-01")
HORIZON = 12
SEED = 42


def metrics(actual: np.ndarray, pred: np.ndarray) -> dict:
    actual, pred = np.asarray(actual, float), np.asarray(pred, float)
    err = pred - actual
    out = {"mae": float(np.mean(np.abs(err))), "rmse": float(np.sqrt(np.mean(err ** 2))), "n": int(len(actual))}
    nz = actual > 0  # MAPE only defined for strictly positive actuals (prices are > 0 after cleaning)
    out["mape_pct"] = float(np.mean(np.abs(err[nz] / actual[nz])) * 100) if nz.any() else None
    return {k: (round(v, 3) if isinstance(v, float) else v) for k, v in out.items()}


def price_metrics(df: pd.DataFrame, r_hat: np.ndarray) -> dict:
    actual = np.exp(df["last_logp"].values + df["y"].values)
    pred = np.exp(df["last_logp"].values + np.clip(r_hat, -0.5, 0.5))
    return metrics(actual, pred)


def X_of(df):
    return np.stack(df["x"].values)


def make_tabular(name: str):
    from sklearn.ensemble import RandomForestRegressor
    from sklearn.linear_model import LinearRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from xgboost import XGBRegressor

    if name == "LinearRegression":
        return make_pipeline(StandardScaler(), LinearRegression())
    if name == "RandomForest":
        return RandomForestRegressor(n_estimators=300, min_samples_leaf=5, max_features=0.5, random_state=SEED, n_jobs=-1)
    if name == "XGBoost":
        return XGBRegressor(n_estimators=400, max_depth=4, learning_rate=0.03, subsample=0.8, colsample_bytree=0.8,
                            min_child_weight=5, reg_lambda=1.0, random_state=SEED, n_jobs=-1, tree_method="hist")
    raise ValueError(name)


def train_lstm(tr: pd.DataFrame, va: pd.DataFrame | None, epochs: int, fixed_epochs: int | None = None):
    import torch
    from torch import nn

    torch.manual_seed(SEED)
    np.random.seed(SEED)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    y_scale = float(np.std(tr["y"].values)) or 1.0
    seq = torch.from_numpy(np.stack(tr["seq"].values))
    st = torch.from_numpy(np.stack(tr["static"].values))
    y = torch.from_numpy((tr["y"].values / y_scale).astype(np.float32))
    net = pf.build_lstm(st.shape[1]).to(device)
    opt = torch.optim.Adam(net.parameters(), lr=1e-3, weight_decay=1e-5)
    loss_fn = nn.HuberLoss(delta=1.0)
    best = (np.inf, None, 0)
    patience, bad = 5, 0
    n_ep = fixed_epochs or epochs
    for ep in range(1, n_ep + 1):
        net.train()
        perm = torch.randperm(len(y))
        for i in range(0, len(y), 256):
            b = perm[i:i + 256]
            opt.zero_grad()
            loss = loss_fn(net(seq[b].to(device), st[b].to(device)), y[b].to(device))
            loss.backward()
            nn.utils.clip_grad_norm_(net.parameters(), 1.0)
            opt.step()
        if va is not None and fixed_epochs is None:
            model = pf.LSTMReturnModel("LSTM", {k: v.detach().cpu().numpy() for k, v in net.state_dict().items()},
                                       static_dim=st.shape[1], y_scale=y_scale)
            r_hat = lstm_predict_rows(model, va)
            mae = price_metrics(va, r_hat)["mae"]
            print(f"    LSTM epoch {ep:2d} valid MAE {mae:.2f}")
            if mae < best[0] - 1e-6:
                best, bad = (mae, {k: v.detach().cpu().clone() for k, v in net.state_dict().items()}, ep), 0
            else:
                bad += 1
                if bad >= patience:
                    break
    if fixed_epochs is None and best[1] is not None:
        net.load_state_dict(best[1])
    model = pf.LSTMReturnModel("LSTM", {k: v.detach().cpu().numpy() for k, v in net.state_dict().items()},
                               static_dim=st.shape[1], y_scale=y_scale)
    return model, best[2] or n_ep


def lstm_predict_rows(model, df: pd.DataFrame) -> np.ndarray:
    import torch

    net = model.net()
    with torch.no_grad():
        out = net(torch.from_numpy(np.stack(df["seq"].values)), torch.from_numpy(np.stack(df["static"].values)))
    model._net = None
    return out.numpy() * model.y_scale


def origins(weekly: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp, step: int = 2):
    """Forecast origins t0 in [start, end) with history up to t0 and actual log prices for t0+1..t0+H."""
    res = []
    for (com, mkt), g in weekly.groupby(["commodity", "market"]):
        g = g.sort_values("week").reset_index(drop=True)
        lp = np.log(g["price"].values)
        obs = g["observed"].values
        idx = np.where((g["week"] >= start) & (g["week"] < end))[0][::step]
        for t0 in idx:
            hist = pf.contiguous_tail(np.exp(lp[: t0 + 1]))
            if len(hist) < pf.MIN_HISTORY_WEEKS:
                continue
            fut = np.full(HORIZON, np.nan)
            for h in range(1, HORIZON + 1):
                if t0 + h < len(g) and obs[t0 + h]:
                    fut[h - 1] = lp[t0 + h]
            if np.isnan(fut).all():
                continue
            res.append({"hist": hist, "week": g["week"].iloc[t0], "commodity": com, "market": mkt, "future": fut})
    return res


def horizon_errors(model, origs) -> np.ndarray:
    """log(actual/pred) for each origin x horizon (NaN where actual missing)."""
    pred = pf.batch_recursive_forecast(model, [(o["hist"], o["week"], o["commodity"]) for o in origs], HORIZON)
    fut = np.stack([o["future"] for o in origs])
    return fut - pred, pred, fut


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw-dir", type=Path, default=ROOT / "datasets" / "market_prices" / "raw")
    ap.add_argument("--epochs", type=int, default=30)
    args = ap.parse_args(argv)
    OUT.mkdir(parents=True, exist_ok=True)
    t_start = time.time()

    raw = pf.load_raw_agmarknet(args.raw_dir)
    clean, clean_stats = pf.clean_records(raw)
    weekly, weekly_stats = pf.to_weekly(clean)
    weekly.to_csv(OUT / "weekly_prices.csv", index=False)
    print(f"Clean rows {clean_stats['rows_clean']}, series {weekly_stats['series_kept']}, weekly rows {weekly_stats['weekly_rows']}")

    sup = pf.build_supervised(weekly, with_sequences=True)
    tr = sup[sup["week"] < TRAIN_END]
    va = sup[(sup["week"] >= TRAIN_END) & (sup["week"] < VALID_END)]
    te = sup[sup["week"] >= VALID_END]
    trva = sup[sup["week"] < VALID_END]
    print(f"Supervised rows: train {len(tr)}, valid {len(va)}, test {len(te)}")
    assert tr["week"].max() < va["week"].min() and va["week"].max() < te["week"].min(), "time split leak"

    comparison = {"NaiveNoChange": {"valid": price_metrics(va, np.zeros(len(va)))}}
    models_tr = {}
    for name in ["LinearRegression", "RandomForest", "XGBoost"]:
        t0 = time.time()
        est = make_tabular(name).fit(X_of(tr), tr["y"].values)
        models_tr[name] = pf.TabularReturnModel(name, est)
        comparison[name] = {"valid": price_metrics(va, est.predict(X_of(va))), "fit_seconds": round(time.time() - t0, 1)}
        print(f"  {name:16s} valid {comparison[name]['valid']}")
    t0 = time.time()
    lstm_model, best_epoch = train_lstm(tr, va, args.epochs)
    models_tr["LSTM"] = lstm_model
    comparison["LSTM"] = {"valid": price_metrics(va, lstm_predict_rows(lstm_model, va)), "best_epoch": best_epoch,
                          "fit_seconds": round(time.time() - t0, 1)}
    print(f"  {'LSTM':16s} valid {comparison['LSTM']['valid']}")
    print(f"  {'NaiveNoChange':16s} valid {comparison['NaiveNoChange']['valid']}")

    # Recursive 1..12-week validation forecasts: the app forecasts several weeks ahead,
    # so selection uses the mean MAE over all horizons (not only one step).
    val_origs = origins(weekly, TRAIN_END, VALID_END - pd.Timedelta(weeks=HORIZON), step=2)
    fut_val = np.stack([o["future"] for o in val_origs])
    naive_val = np.array([o["hist"][-1] for o in val_origs])
    naive_h = [float(np.nanmean(np.abs(np.exp(fut_val[:, h]) - np.exp(naive_val)))) for h in range(HORIZON)]
    comparison["NaiveNoChange"]["valid_multi_horizon_mae"] = round(float(np.mean(naive_h)), 3)
    val_errors = {}
    ml_names = ["LinearRegression", "RandomForest", "XGBoost", "LSTM"]
    for name in ml_names:
        _, pred_v, _ = horizon_errors(models_tr[name], val_origs)
        per_h = [float(np.nanmean(np.abs(np.exp(fut_val[:, h]) - np.exp(pred_v[:, h])))) for h in range(HORIZON)]
        comparison[name]["valid_multi_horizon_mae"] = round(float(np.mean(per_h)), 3)
        comparison[name]["valid_mae_by_horizon"] = [round(v, 2) for v in per_h]
        val_errors[name] = fut_val - pred_v
        print(f"  {name:16s} valid mean MAE over 1-{HORIZON} weeks: {comparison[name]['valid_multi_horizon_mae']}")
    print(f"  {'NaiveNoChange':16s} valid mean MAE over 1-{HORIZON} weeks: {comparison['NaiveNoChange']['valid_multi_horizon_mae']}")
    best_name = min(ml_names, key=lambda n: comparison[n]["valid_multi_horizon_mae"])
    beats_naive = comparison[best_name]["valid_multi_horizon_mae"] < comparison["NaiveNoChange"]["valid_multi_horizon_mae"]
    print(f"Selected by validation multi-horizon MAE: {best_name} (beats naive baseline: {beats_naive})")

    # Prediction intervals from validation residuals of the train-fitted model.
    err_val = val_errors[best_name]
    q_lo = [float(np.nanquantile(err_val[:, h], 0.10)) for h in range(HORIZON)]
    q_hi = [float(np.nanquantile(err_val[:, h], 0.90)) for h in range(HORIZON)]

    # Refit on train+valid, single evaluation on test.
    if best_name == "LSTM":
        final, _ = train_lstm(trva, None, args.epochs, fixed_epochs=best_epoch)
        r_te = lstm_predict_rows(final, te)
    else:
        est = make_tabular(best_name).fit(X_of(trva), trva["y"].values)
        final = pf.TabularReturnModel(best_name, est)
        r_te = est.predict(X_of(te))
    test_1step = price_metrics(te, r_te)
    naive_test = price_metrics(te, np.zeros(len(te)))
    per_com = {}
    for com, g in te.assign(r=r_te).groupby("commodity"):
        per_com[com] = {"model": price_metrics(g, g["r"].values), "naive": price_metrics(g, np.zeros(len(g)))}

    test_origs = origins(weekly, VALID_END, weekly["week"].max() - pd.Timedelta(weeks=1), step=2)
    err_te, pred_te, fut_te = horizon_errors(final, test_origs)
    horizon_eval = {}
    for h in range(HORIZON):
        m = ~np.isnan(fut_te[:, h])
        a, p = np.exp(fut_te[m, h]), np.exp(pred_te[m, h])
        naive = np.exp(np.array([o["hist"][-1] for o in test_origs]))[m]
        covered = (err_te[m, h] >= q_lo[h]) & (err_te[m, h] <= q_hi[h])
        horizon_eval[str(h + 1)] = {"model": metrics(a, p), "naive": metrics(a, naive),
                                   "interval_80_coverage": round(float(covered.mean()), 3)}
    print(f"Test one-step: {test_1step}  (naive {naive_test})")
    for h in ["1", "4", "8", "12"]:
        print(f"  h={h:>2}: model MAE {horizon_eval[h]['model']['mae']}, naive MAE {horizon_eval[h]['naive']['mae']}, "
              f"80% interval coverage {horizon_eval[h]['interval_80_coverage']}")

    joblib.dump(final, OUT / "model.joblib")
    series_info = (weekly[weekly["observed"]].groupby(["commodity", "market"])["week"]
                   .agg(["min", "max", "count"]).reset_index())
    meta = {
        "model_name": best_name,
        "version": datetime.now(timezone.utc).strftime("%Y%m%d%H%M"),
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "target": "next-week log return of weekly median modal price (Rs/quintal); forecasts are recursive",
        "selection_metric": "mean validation MAE (Rs/quintal) of recursive forecasts over horizons 1-12 weeks",
        "selected_beats_naive_on_validation": bool(beats_naive),
        "split": {"train_end_exclusive": str(TRAIN_END.date()), "valid_end_exclusive": str(VALID_END.date()),
                  "rows": {"train": int(len(tr)), "valid": int(len(va)), "test": int(len(te))}},
        "comparison": comparison,
        "test_one_step": test_1step,
        "test_one_step_naive": naive_test,
        "test_per_commodity": per_com,
        "test_by_horizon": horizon_eval,
        "interval": {"type": "empirical 10th-90th percentile of validation log errors per horizon",
                     "q_lo": q_lo, "q_hi": q_hi},
        "max_horizon_weeks": HORIZON,
        "features": pf.TAB_FEATURES,
        "data": {"source": "AGMARKNET (Govt. of India) daily mandi prices, five Chhattisgarh districts",
                 **clean_stats, **weekly_stats,
                 "first_week": str(weekly["week"].min().date()), "last_week": str(weekly["week"].max().date()),
                 "arrivals_available": False},
        "series": [{"commodity": r.commodity, "market": r.market, "first_week": str(r["min"].date()),
                    "last_week": str(r["max"].date()), "observed_weeks": int(r["count"])}
                   for _, r in series_info.iterrows()],
        "train_seconds": round(time.time() - t_start, 1),
    }
    (OUT / "metadata.json").write_text(json.dumps(meta, indent=2))
    print(f"Saved model to {OUT} in {meta['train_seconds']}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
