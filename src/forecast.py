"""
Live forecast: the next week that can be forecast from the data in the database, with its risk tier and
capacity/cost. Also exports the URTI history. Both go to small CSVs the dashboard reads (it can't read the
git-ignored database). Run from the repo root after extract_environment.py and features are up to date.

Each run also records the forecast in results/forecast_log.csv (one row per forecast week, alongside the naive
forecast) and fills in actuals once CDA has published them, so the live-weeks rule in decisions.md (Sprint Day 6:
beat naive on MAE over 13 live weeks) can be checked.

Weekly routine (Sunday): `python src/extract_environment.py` (fetches up to yesterday), add any new URTI
bulletin (notebook 01), then run this.
"""

import sqlite3
from pathlib import Path
import numpy as np
import pandas as pd

from baseline import published, fit_change, predict_level, TEST_START
from features import load_weekly, add_features, build_features, FEATURE_COLS, TARGET, LATEST_URTI_LAG
from risk import assign_tier, actual_cutoffs, capacity_cost, LOW_PCT, HIGH_PCT, FINAL_MODEL
from haze import HAZE_PSI

FORECAST_PATH = Path("results/latest_forecast.csv")
HISTORY_PATH = Path("results/urti_history.csv")
TEST_RESULTS = Path("results/results.csv")  # walk-forward test year, from evaluate.py
LOG_PATH = Path("results/forecast_log.csv")
LIVE_REVIEW_WEEKS = 13  # live-weeks rule, decisions.md Sprint Day 6

def forecast_week(raw):
    """Latest week whose features are all available: its URTI lags 2-3 must be published and its
    previous week's weather complete (weather lag 1)."""
    last_urti = raw[TARGET].last_valid_index()
    last_weather = raw["avg_temp"].last_valid_index()
    return min(last_urti + pd.Timedelta(weeks=LATEST_URTI_LAG), last_weather + pd.Timedelta(weeks=1))

def update_log(log, row, actuals):
    """Add or replace this week's forecast (a rerun on the same data gives the same row), then fill in the
    actual and both errors for every logged week CDA has published since."""
    earlier = log[log["week_start"] != row["week_start"]] if len(log) else log
    log = pd.concat([earlier, pd.DataFrame([row])], ignore_index=True)
    log = log.sort_values("week_start").reset_index(drop=True)
    log["actual"] = log["week_start"].map(actuals)
    log["error"] = log["actual"] - log["forecast"]
    log["naive_error"] = log["actual"] - log["naive"]
    return log

def last_week_psi(conn, week):
    """Highest daily PSI in the week before the forecast week (the haze rule's measure, see haze.py), and how
    many of its 7 days have PSI. The dashboard shows a haze alert when it's above HAZE_PSI."""
    start, end = (week - pd.Timedelta(weeks=1)).date(), (week - pd.Timedelta(days=1)).date()
    return conn.execute("SELECT MAX(daily_avg_psi), COUNT(*) FROM daily_psi WHERE date BETWEEN ? AND ?",
                        (start.isoformat(), end.isoformat())).fetchone()

if __name__ == "__main__":
    conn = sqlite3.connect("data/environment.db")
    raw = load_weekly(conn)
    df = build_features(conn)
    week = forecast_week(raw)
    psi_max, psi_days = last_week_psi(conn, week)
    conn.close()

    raw = raw.reindex(pd.date_range(raw.index.min(), week, freq="W-SUN", name="week_start"))
    week_row = add_features(raw).loc[[week]]
    X = week_row[FEATURE_COLS]
    if X.isna().any(axis=None):
        raise ValueError(f"Missing features for {week.date()}: {X.columns[X.isna().iloc[0]].tolist()}")

    train = published(df, week)
    model = fit_change(train, FEATURE_COLS)  # the final model (FINAL_MODEL): predicts the change, with weather
    pred = predict_level(model, week_row, change=True)[0]
    low_cut, high_cut = np.percentile(predict_level(model, train, change=True), [LOW_PCT, HIGH_PCT])
    tier = assign_tier(pd.Series([pred]), low_cut, high_cut).iloc[0]

    base = published(df, TEST_START)[TARGET]  # same training weeks as Day 1 for the actual-scale cut-offs
    low, high = actual_cutoffs(base)
    cost = capacity_cost(pd.Series([pred]), base.median()).iloc[0]

    # Likely range: the middle 80% of walk-forward errors (actual - forecast) on the test year
    test = pd.read_csv(TEST_RESULTS)
    err_lo, err_hi = np.percentile(test["actual"] - test[FINAL_MODEL], [10, 90])

    out = pd.DataFrame([{
        "week_start": week.date(), "week_end": (week + pd.Timedelta(days=6)).date(),
        "forecast": round(pred, 1), "tier": tier,
        "err_p10": round(err_lo, 1), "err_p90": round(err_hi, 1),
        "likely_low": round(pred + err_lo, 1), "likely_high": round(pred + err_hi, 1),
        "tier_low_cut": round(low_cut, 1), "tier_high_cut": round(high_cut, 1),
        "urti_low": round(low, 1), "urti_high": round(high, 1), "typical_week": round(base.median(), 1),
        "latest_urti_week": train.index.max().date(), "train_weeks": len(train),
        "psi_last_week_max": psi_max, "psi_last_week_days": psi_days,
        "haze_alert": bool(psi_max is not None and psi_max > HAZE_PSI),
        **cost.round(1).to_dict(),
    }])
    FORECAST_PATH.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(FORECAST_PATH, index=False)

    hist = raw[[TARGET]].dropna().reset_index()
    hist["week_end"] = hist["week_start"] + pd.Timedelta(days=6)
    for col in ["week_start", "week_end"]:
        hist[col] = hist[col].dt.date
    hist[["week_start", "week_end", TARGET]].round(1).to_csv(HISTORY_PATH, index=False)

    actuals = raw[TARGET].dropna()
    actuals.index = actuals.index.date
    log = pd.read_csv(LOG_PATH, parse_dates=["week_start"]) if LOG_PATH.exists() else pd.DataFrame()
    if not log.empty:
        log["week_start"] = log["week_start"].dt.date
    log = update_log(log, {
        "week_start": week.date(), "week_end": (week + pd.Timedelta(days=6)).date(), "made_with_urti_to":
        train.index.max().date(), "forecast": round(pred, 1), "naive": round(week_row[f"urti_lag{LATEST_URTI_LAG}"].iloc[0], 1),
        "likely_low": round(pred + err_lo, 1), "likely_high": round(pred + err_hi, 1), "tier": tier,
    }, actuals.to_dict())
    log.round(1).to_csv(LOG_PATH, index=False)

    print(out.T.to_string(header=False))
    print(f"\nSaved {FORECAST_PATH} and {HISTORY_PATH} ({len(hist)} weeks)")
    scored = log.dropna(subset=["actual"])
    print(f"Saved {LOG_PATH}: {len(log)} live weeks logged, {len(scored)} scored")
    if len(scored):
        print(f"Live MAE so far: model {scored['error'].abs().mean():.1f}, naive {scored['naive_error'].abs().mean():.1f} "
              f"({len(scored)} of the {LIVE_REVIEW_WEEKS} weeks for the review)")
