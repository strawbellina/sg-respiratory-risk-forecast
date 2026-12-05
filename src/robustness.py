"""
Robustness checks (Sprint Day 6, see decisions.md). Two questions:
  1. Would a standard ML model clearly beat ridge? Random forest and gradient boosting are run under the same
     walk-forward as evaluate.py (refit every week on data published by that Sunday, hyperparameters chosen each
     time by the same time-ordered cross-validation), predicting both the level and the change.
  2. Could the high tier's edge over naive be luck? A moving-block bootstrap of the 52 test weeks (blocks of 4,
     so neighbouring weeks stay together) counts how often the final model keeps fewer false alarms and a
     higher PR AUC than naive.
This is a check, not a new model-selection round: adding candidates after the test year has been seen would be
choosing on the test set, so a tree model that does better is reported and left as future work.
Run from the repo root after evaluate.py and risk.py.
"""

import sqlite3
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.metrics import average_precision_score
from sklearn.model_selection import GridSearchCV, TimeSeriesSplit

from baseline import split, published, LAG, TEST_START
from features import build_features, FEATURE_COLS, TARGET, LATEST_URTI_LAG
from risk import FINAL_MODEL, actual_cutoffs

OUT_PATH = Path("results/robustness.csv")
RESULTS_PATH = Path("results/results.csv")
RISK_PATH = Path("results/risk.csv")

# Small grids, fixed before running; scored by MAE like ridge's alpha
TREES = {
    "random_forest": (RandomForestRegressor(n_estimators=200, random_state=0, n_jobs=-1),
                      {"min_samples_leaf": [3, 10], "max_features": [1.0, 0.5]}),
    "gradient_boosting": (GradientBoostingRegressor(learning_rate=0.05, subsample=0.8, random_state=0),
                          {"max_depth": [2, 3], "n_estimators": [100, 300]}),
}
N_BOOT, BLOCK = 10_000, 4

# ---------- 1. Tree models ----------

def fit_tree(train, estimator, grid, change):
    y = train[TARGET] - train[LAG] if change else train[TARGET]
    cv = TimeSeriesSplit(n_splits=5, gap=LATEST_URTI_LAG - 1)
    return GridSearchCV(estimator, grid, cv=cv, scoring="neg_mean_absolute_error").fit(train[FEATURE_COLS], y)

def walk_forward_tree(df, test, estimator, grid, change):
    preds = {}
    for week in test.index:
        model = fit_tree(published(df, week), estimator, grid, change)
        pred = model.predict(test.loc[[week], FEATURE_COLS])[0]
        preds[week] = pred + test.at[week, LAG] if change else pred
    return pd.Series(preds)

def summarise(results, high):
    is_high = results["actual"] > high
    rows = {}
    for name in results.columns.drop("actual"):
        err = results["actual"] - results[name]
        rows[name] = {"MAE": err.abs().mean(), "RMSE": np.sqrt((err ** 2).mean()), "mean error": err.mean(),
                      "PR AUC (high weeks)": average_precision_score(is_high, results[name])}
    return pd.DataFrame(rows).T.sort_values("MAE")

# ---------- 2. Is the tier edge luck? ----------

def block_bootstrap(is_high, flagged_model, flagged_naive, score_model, score_naive, seed=0):
    rng = np.random.default_rng(seed)
    n = len(is_high)
    fewer_fa, higher_ap, ap_diff = [], [], []
    for _ in range(N_BOOT):
        starts = rng.integers(0, n - BLOCK + 1, size=n // BLOCK)
        idx = np.concatenate([np.arange(s, s + BLOCK) for s in starts])
        h = is_high[idx]
        if h.all() or not h.any():
            continue
        fa_model, fa_naive = (flagged_model[idx] & ~h).sum(), (flagged_naive[idx] & ~h).sum()
        diff = average_precision_score(h, score_model[idx]) - average_precision_score(h, score_naive[idx])
        fewer_fa.append(fa_model < fa_naive)
        higher_ap.append(diff > 0)
        ap_diff.append(diff)
    return {"resamples": len(ap_diff), "share with fewer false alarms": np.mean(fewer_fa),
            "share with higher PR AUC": np.mean(higher_ap),
            "PR AUC difference, 5th pct": np.percentile(ap_diff, 5),
            "PR AUC difference, 95th pct": np.percentile(ap_diff, 95)}

# ---------- Main ----------

if __name__ == "__main__":
    conn = sqlite3.connect("data/environment.db")
    df = build_features(conn)
    conn.close()
    _, test = split(df)

    ridge = pd.read_csv(RESULTS_PATH, parse_dates=["week_start"]).set_index("week_start")
    risk = pd.read_csv(RISK_PATH, parse_dates=["week_start"]).set_index("week_start")
    _, high = actual_cutoffs(published(df, TEST_START)[TARGET])  # the fixed 80th-percentile cut-off (2779)

    results = ridge[["actual", "naive", "ridge_weather", FINAL_MODEL]].copy()
    for name, (estimator, grid) in TREES.items():
        for change in (False, True):
            col = f"{name}_{'change' if change else 'level'}"
            print(f"walk-forward: {col}")
            results[col] = walk_forward_tree(df, test, estimator, grid, change)

    table = summarise(results, high)
    print(f"\n1. Walk-forward over {len(results)} test weeks, ridge vs tree models (avg daily attendances)")
    print(table.round(2).to_string())

    is_high = (risk["actual_tier"] == "high").to_numpy()
    boot = block_bootstrap(is_high, (risk["forecast_tier"] == "high").to_numpy(),
                           (ridge["naive"] > high).to_numpy(), risk[FINAL_MODEL].to_numpy(),
                           ridge["naive"].to_numpy())
    print(f"\n2. High tier, final model vs naive, moving-block bootstrap ({BLOCK}-week blocks)")
    for k, v in boot.items():
        print(f"  {k}: {v:.2f}" if isinstance(v, float) else f"  {k}: {v}")

    out = results.round(1)
    out.index = out.index.date
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(OUT_PATH, index_label="week_start")
    print(f"\nSaved {OUT_PATH}")
