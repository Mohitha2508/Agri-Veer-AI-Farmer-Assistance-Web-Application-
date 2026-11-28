"""Train and select the crop recommendation model.

Pipeline: validation -> EDA -> stratified train/test split -> 5-fold CV of
Decision Tree, Random Forest and XGBoost on the training split -> select the
best model by mean CV macro-F1 -> refit on the full training split -> single
evaluation on the held-out test split -> persist model + metadata.

Usage:
    python scripts/train_crop_model.py [--data datasets/crop/Crop_recommendation.csv]

Outputs (ml_models/crop_recommendation/):
    model.joblib       fitted sklearn Pipeline + label classes
    metadata.json      metrics, CV results, feature importances, crop profiles
    eda/*.png, eda.json exploratory data analysis artefacts
"""
from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
import xgboost
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score
from sklearn.model_selection import StratifiedKFold, cross_validate, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import LabelEncoder
from sklearn.tree import DecisionTreeClassifier
from xgboost import XGBClassifier

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = ROOT / "datasets" / "crop" / "Crop_recommendation.csv"
OUT_DIR = ROOT / "ml_models" / "crop_recommendation"

FEATURES = ["N", "P", "K", "temperature", "humidity", "ph", "rainfall"]
TARGET = "label"
# Physically plausible bounds used for dataset validation (and mirrored by the API).
BOUNDS = {
    "N": (0, 300), "P": (0, 300), "K": (0, 300), "temperature": (-10, 60),
    "humidity": (0, 100), "ph": (0, 14), "rainfall": (0, 5000),
}
SEED = 42


def load_and_validate(path: Path) -> tuple[pd.DataFrame, dict]:
    if not path.exists():
        sys.exit(f"Dataset not found: {path}\nRun: python scripts/download_datasets.py --crop")
    df = pd.read_csv(path)
    missing_cols = [c for c in FEATURES + [TARGET] if c not in df.columns]
    if missing_cols:
        sys.exit(f"Dataset is missing columns: {missing_cols}")
    report = {"rows_raw": int(len(df)), "missing_values": {c: int(df[c].isna().sum()) for c in FEATURES + [TARGET]}}
    df = df[FEATURES + [TARGET]].copy()
    df[TARGET] = df[TARGET].astype(str).str.strip().str.lower()
    for c in FEATURES:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    out_of_range = {}
    for c, (lo, hi) in BOUNDS.items():
        bad = (df[c] < lo) | (df[c] > hi)
        out_of_range[c] = int(bad.sum())
        df.loc[bad, c] = np.nan  # treat implausible values as missing -> imputed
    report["out_of_range_set_to_nan"] = out_of_range
    before = len(df)
    df = df.dropna(subset=[TARGET]).drop_duplicates()
    report["duplicates_or_unlabelled_removed"] = int(before - len(df))
    report["rows_clean"] = int(len(df))
    report["classes"] = int(df[TARGET].nunique())
    return df, report


def run_eda(df: pd.DataFrame, out: Path) -> dict:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    eda_dir = out / "eda"
    eda_dir.mkdir(parents=True, exist_ok=True)
    summary = {
        "class_distribution": df[TARGET].value_counts().sort_index().to_dict(),
        "describe": json.loads(df[FEATURES].describe().round(3).to_json()),
        "correlation": json.loads(df[FEATURES].corr().round(3).to_json()),
    }
    fig, ax = plt.subplots(figsize=(10, 4))
    df[TARGET].value_counts().sort_index().plot.bar(ax=ax, color="#2e7d32")
    ax.set_title("Samples per crop")
    fig.tight_layout()
    fig.savefig(eda_dir / "class_distribution.png", dpi=110)
    plt.close(fig)

    corr = df[FEATURES].corr()
    fig, ax = plt.subplots(figsize=(6, 5))
    im = ax.imshow(corr, cmap="Greens", vmin=-1, vmax=1)
    ax.set_xticks(range(len(FEATURES)), FEATURES, rotation=45)
    ax.set_yticks(range(len(FEATURES)), FEATURES)
    for i in range(len(FEATURES)):
        for j in range(len(FEATURES)):
            ax.text(j, i, f"{corr.iloc[i, j]:.2f}", ha="center", va="center", fontsize=7)
    fig.colorbar(im)
    ax.set_title("Feature correlation")
    fig.tight_layout()
    fig.savefig(eda_dir / "correlation.png", dpi=110)
    plt.close(fig)

    fig, axes = plt.subplots(2, 4, figsize=(14, 6))
    for ax, c in zip(axes.flat, FEATURES):
        ax.hist(df[c].dropna(), bins=30, color="#66bb6a")
        ax.set_title(c)
    axes.flat[-1].axis("off")
    fig.tight_layout()
    fig.savefig(eda_dir / "feature_histograms.png", dpi=110)
    plt.close(fig)
    (out / "eda.json").write_text(json.dumps(summary, indent=2))
    return summary


def candidates(n_classes: int) -> dict[str, Pipeline]:
    # Tree ensembles are scale invariant, so no feature scaling is applied.
    imp = ("impute", SimpleImputer(strategy="median"))
    return {
        "DecisionTree": Pipeline([imp, ("model", DecisionTreeClassifier(random_state=SEED, min_samples_leaf=2))]),
        "RandomForest": Pipeline([imp, ("model", RandomForestClassifier(n_estimators=300, random_state=SEED, n_jobs=-1))]),
        "XGBoost": Pipeline([
            imp,
            ("model", XGBClassifier(
                n_estimators=300, max_depth=6, learning_rate=0.1, subsample=0.9, colsample_bytree=0.9,
                objective="multi:softprob", num_class=n_classes, eval_metric="mlogloss",
                random_state=SEED, n_jobs=-1, tree_method="hist",
            )),
        ]),
    }


def crop_profiles(df: pd.DataFrame) -> dict:
    prof = {}
    for crop, g in df.groupby(TARGET):
        prof[crop] = {
            c: {
                "mean": round(float(g[c].mean()), 3),
                "p10": round(float(g[c].quantile(0.10)), 3),
                "p90": round(float(g[c].quantile(0.90)), 3),
            }
            for c in FEATURES
        }
    return prof


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=DEFAULT_DATA)
    ap.add_argument("--test-size", type=float, default=0.2)
    args = ap.parse_args(argv)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    df, data_report = load_and_validate(args.data)
    print(f"Loaded {data_report['rows_clean']} rows, {data_report['classes']} crops")
    eda = run_eda(df, OUT_DIR)

    le = LabelEncoder().fit(df[TARGET])
    X, y = df[FEATURES], le.transform(df[TARGET])
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=args.test_size, stratify=y, random_state=SEED)

    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=SEED)
    cv_results = {}
    for name, pipe in candidates(len(le.classes_)).items():
        t0 = time.time()
        res = cross_validate(pipe, X_tr, y_tr, cv=cv, scoring=["accuracy", "f1_macro"], n_jobs=1)
        cv_results[name] = {
            "cv_accuracy_mean": round(float(res["test_accuracy"].mean()), 4),
            "cv_accuracy_std": round(float(res["test_accuracy"].std()), 4),
            "cv_f1_macro_mean": round(float(res["test_f1_macro"].mean()), 4),
            "cv_f1_macro_std": round(float(res["test_f1_macro"].std()), 4),
            "cv_seconds": round(time.time() - t0, 2),
        }
        print(f"{name:13s} CV acc={cv_results[name]['cv_accuracy_mean']:.4f} "
              f"F1={cv_results[name]['cv_f1_macro_mean']:.4f} +/- {cv_results[name]['cv_f1_macro_std']:.4f}")

    # Selection on validation (CV) only; ties broken by accuracy, then lower std.
    best_name = max(cv_results, key=lambda n: (cv_results[n]["cv_f1_macro_mean"],
                                               cv_results[n]["cv_accuracy_mean"],
                                               -cv_results[n]["cv_f1_macro_std"]))
    print(f"Selected: {best_name}")

    test_results = {}
    fitted = {}
    for name, pipe in candidates(len(le.classes_)).items():
        pipe.fit(X_tr, y_tr)
        pred = pipe.predict(X_te)
        test_results[name] = {
            "test_accuracy": round(float(accuracy_score(y_te, pred)), 4),
            "test_f1_macro": round(float(f1_score(y_te, pred, average="macro")), 4),
        }
        fitted[name] = pipe
    best = fitted[best_name]
    pred = best.predict(X_te)
    report = classification_report(y_te, pred, target_names=le.classes_, output_dict=True, zero_division=0)
    cm = confusion_matrix(y_te, pred).tolist()
    importances = dict(zip(FEATURES, map(float, best.named_steps["model"].feature_importances_)))
    importances = {k: round(v, 4) for k, v in sorted(importances.items(), key=lambda kv: -kv[1])}

    joblib.dump({"pipeline": best, "classes": list(le.classes_), "features": FEATURES}, OUT_DIR / "model.joblib")
    meta = {
        "model_name": best_name,
        "version": datetime.now(timezone.utc).strftime("%Y%m%d%H%M"),
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "selection_metric": "mean 5-fold stratified CV macro-F1 on the training split",
        "dataset": {"path": str(args.data.relative_to(ROOT)) if args.data.is_relative_to(ROOT) else str(args.data),
                    **data_report, "train_rows": int(len(X_tr)), "test_rows": int(len(X_te))},
        "features": FEATURES,
        "classes": list(le.classes_),
        "cv_results": cv_results,
        "test_results_all_models": test_results,
        "test_metrics": {
            "accuracy": test_results[best_name]["test_accuracy"],
            "f1_macro": test_results[best_name]["test_f1_macro"],
            "per_class": {k: {m: round(v, 4) for m, v in r.items()} for k, r in report.items() if k in le.classes_},
        },
        "confusion_matrix": cm,
        "feature_importances": importances,
        "feature_ranges": {c: [float(df[c].min()), float(df[c].max())] for c in FEATURES},
        "crop_profiles": crop_profiles(df),
        "eda_summary": {"class_distribution": eda["class_distribution"]},
        "environment": {"python": platform.python_version(), "sklearn": sklearn.__version__, "xgboost": xgboost.__version__},
        "notes": "The dataset has no soil-type column; soil type is accepted by the API for context only and is not a model feature.",
    }
    (OUT_DIR / "metadata.json").write_text(json.dumps(meta, indent=2))
    print(json.dumps({"selected": best_name, "test": test_results[best_name]}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
