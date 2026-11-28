"""Re-evaluate the saved models and print a summary of their recorded metrics.

* Crop: reloads model.joblib and re-scores the same stratified test split
  (same seed) to confirm the stored metrics are reproducible.
* Disease: reloads model.pt and re-scores the stored test split (same seed /
  stratification as training) when the image dataset is present.
* Price: reloads model.joblib and recomputes one-step test MAE/RMSE/MAPE on
  the time-based test period.

Usage:
    python scripts/evaluate_models.py [--skip-disease]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
MODELS = ROOT / "ml_models"


def crop() -> None:
    import joblib
    import pandas as pd
    from sklearn.metrics import accuracy_score, f1_score
    from sklearn.model_selection import train_test_split

    from scripts.train_crop_model import FEATURES, SEED, TARGET, load_and_validate

    path = MODELS / "crop_recommendation" / "model.joblib"
    if not path.exists():
        print("[crop] model missing - run scripts/train_crop_model.py")
        return
    meta = json.loads((MODELS / "crop_recommendation" / "metadata.json").read_text())
    bundle = joblib.load(path)
    df, _ = load_and_validate(ROOT / meta["dataset"]["path"])
    classes = bundle["classes"]
    y = df[TARGET].map({c: i for i, c in enumerate(classes)}).values
    _, X_te, _, y_te = train_test_split(df[FEATURES], y, test_size=meta["dataset"]["test_rows"] / meta["dataset"]["rows_clean"],
                                        stratify=y, random_state=SEED)
    pred = bundle["pipeline"].predict(pd.DataFrame(X_te, columns=FEATURES))
    print(f"[crop] {meta['model_name']}: re-evaluated test accuracy {accuracy_score(y_te, pred):.4f} "
          f"(stored {meta['test_metrics']['accuracy']}), macro-F1 {f1_score(y_te, pred, average='macro'):.4f}")
    for name, r in meta["cv_results"].items():
        print(f"       CV {name:13s} F1 {r['cv_f1_macro_mean']:.4f} ± {r['cv_f1_macro_std']:.4f}")


def price() -> None:
    import joblib

    from scripts.train_price_model import VALID_END, X_of, price_metrics
    from services import price_features as pf

    d = MODELS / "price_forecasting"
    if not (d / "model.joblib").exists():
        print("[price] model missing - run scripts/train_price_model.py")
        return
    import pandas as pd

    meta = json.loads((d / "metadata.json").read_text())
    model = joblib.load(d / "model.joblib")
    weekly = pd.read_csv(d / "weekly_prices.csv", parse_dates=["week"])
    weekly["observed"] = weekly["observed"].astype(bool)
    sup = pf.build_supervised(weekly, with_sequences=model.kind == "lstm")
    te = sup[sup["week"] >= VALID_END]
    if model.kind == "lstm":
        from scripts.train_price_model import lstm_predict_rows

        r_hat = lstm_predict_rows(model, te)
    else:
        r_hat = model.estimator.predict(X_of(te))
    m = price_metrics(te, r_hat)
    print(f"[price] {meta['model_name']}: re-evaluated one-step test {m} (stored {meta['test_one_step']})")
    for h in ["1", "4", "8", "12"]:
        e = meta["test_by_horizon"][h]
        print(f"        h={h:>2} wk: MAE {e['model']['mae']:.1f} vs naive {e['naive']['mae']:.1f}, "
              f"80% interval coverage {e['interval_80_coverage']:.2f}")


def disease() -> None:
    d = MODELS / "disease_detection"
    if not (d / "model.pt").exists():
        print("[disease] weights missing - run scripts/train_disease_model.py")
        return
    meta = json.loads((d / "metadata.json").read_text())
    data_dir = Path(meta["dataset"]["path"])
    if not data_dir.exists():
        print(f"[disease] stored test accuracy {meta['test_metrics']['accuracy']} (dataset not present for re-evaluation)")
        return
    import torch
    from sklearn.metrics import accuracy_score, f1_score
    from sklearn.model_selection import train_test_split
    from torch.utils.data import DataLoader

    from scripts.train_disease_model import SEED, ImageList, scan
    from services import disease_model as dm

    classes, samples, _ = scan(data_dir, 1)
    assert classes == meta["classes"], "class list differs from training"
    labels = np.array([s[1] for s in samples])
    idx = np.arange(len(samples))
    _, tmp = train_test_split(idx, test_size=0.30, stratify=labels, random_state=SEED)
    _, te_idx = train_test_split(tmp, test_size=0.50, stratify=labels[tmp], random_state=SEED)
    net = dm.build_model(len(classes))
    net.load_state_dict(torch.load(d / "model.pt", map_location="cpu", weights_only=True))
    net.eval()
    preds, ys = [], []
    with torch.no_grad():
        for x, y in DataLoader(ImageList([samples[i] for i in te_idx], dm.eval_transform()), batch_size=64):
            preds.append(net(x).argmax(1).numpy())
            ys.append(y.numpy())
    p, y = np.concatenate(preds), np.concatenate(ys)
    print(f"[disease] MobileNetV2: re-evaluated test accuracy {accuracy_score(y, p):.4f} "
          f"(stored {meta['test_metrics']['accuracy']}), macro-F1 {f1_score(y, p, average='macro'):.4f}, n={len(y)}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-disease", action="store_true")
    a = ap.parse_args(argv)
    crop()
    price()
    if not a.skip_disease:
        disease()
    return 0


if __name__ == "__main__":
    sys.exit(main())
