"""
Risk/cost layer: turns the final model's walk-forward forecasts into low/medium/high tiers, scores the
high tier against actual URTI, and converts the forecast into extra polyclinic visits and a cost range.
Reads results/results.csv (from evaluate.py). Run from the repo root after evaluate.py.
"""

import sqlite3
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

# Tier cut-offs as percentiles, fixed in decisions.md before the haze weeks were looked at
LOW_PCT, HIGH_PCT = 50, 80
TIERS = ["low", "medium", "high"]

# Polyclinic consultation fee per visit, SingHealth Polyclinics "Charges & Payment" (checked 2026-11-27):
# https://polyclinic.singhealth.com.sg/clinic-visit/charges-and-payment
# Cost uses the non-resident fee as the full (unsubsidised) cost of a visit to the system, since the subsidy is
# still paid by someone (Sprint Day 5; Day 1 showed both fees as a range). Consultation only, so a lower bound.
COST_PER_VISIT = 90.36
CITIZEN_FEE = 19.60  # what a subsidised citizen pays of that, shown for context only

RESULTS_PATH = Path("results/results.csv")
RISK_PATH = Path("results/risk.csv")
FINAL_MODEL = "ridge_change"  # lowest walk-forward MAE (evaluate.py); predicts the change, see decisions.md Day 5

# ---------- Tiers ----------

def assign_tier(value, low_cut, high_cut):
    """Works on scalars or aligned Series/arrays."""
    return pd.Series(np.select([value > high_cut, value >= low_cut], ["high", "medium"], "low"),
                     index=getattr(value, "index", None))

def actual_cutoffs(train_target):
    """Truth cut-offs from training-period URTI only."""
    return np.percentile(train_target, [LOW_PCT, HIGH_PCT])

# ---------- Evaluation ----------

def evaluate_high_tier(is_high, flagged, score):
    """Counts first, since with ~14 high weeks one week moves recall by ~7 points."""
    caught = int((is_high & flagged).sum())
    n_high, n_flagged = int(is_high.sum()), int(flagged.sum())
    return {
        "high weeks": n_high,
        "flagged high": n_flagged,
        "caught": caught,
        "false alarms": n_flagged - caught,
        "recall": caught / n_high if n_high else np.nan,
        "precision": caught / n_flagged if n_flagged else np.nan,
        "ROC AUC": roc_auc_score(is_high, score),
    }

# ---------- Capacity / cost ----------

def capacity_cost(forecast, typical):
    """Extra visits in the week above a typical week (training median), and their full cost.
    URTI is average daily attendances, so x 7 gives the weekly total. Quieter weeks count as 0 extra."""
    extra_daily = (forecast - typical).clip(lower=0)
    out = pd.DataFrame({"extra_daily_visits": extra_daily, "extra_weekly_visits": extra_daily * 7})
    out["extra_cost"] = out["extra_weekly_visits"] * COST_PER_VISIT
    return out

# ---------- Main ----------

if __name__ == "__main__":
    from baseline import published, TEST_START
    from features import build_features, TARGET

    conn = sqlite3.connect("data/environment.db")
    train = published(build_features(conn), TEST_START)  # the same 135 training weeks as Week 7
    conn.close()

    low, high = actual_cutoffs(train[TARGET])
    typical = train[TARGET].median()
    print(f"Actual tiers from {len(train)} training weeks: low < {low:.0f}, high > {high:.0f}; "
          f"typical week (median) {typical:.0f}\n")

    r = pd.read_csv(RESULTS_PATH, parse_dates=["week_start", "week_end"]).set_index("week_start")
    r["actual_tier"] = assign_tier(r["actual"], low, high)
    r["forecast_tier"] = assign_tier(r[FINAL_MODEL], r["low_cut"], r["high_cut"])
    is_high = r["actual_tier"] == "high"

    scores = {
        "Final model (own-scale cut-offs)": evaluate_high_tier(
            is_high, r["forecast_tier"] == "high", r[FINAL_MODEL]),
        "Final model (fixed URTI cut-off)": evaluate_high_tier(
            is_high, r[FINAL_MODEL] > high, r[FINAL_MODEL]),
        "Naive (fixed URTI cut-off)": evaluate_high_tier(is_high, r["naive"] > high, r["naive"]),
    }
    table = pd.DataFrame(scores).T
    counts = ["high weeks", "flagged high", "caught", "false alarms"]
    table[counts] = table[counts].astype(int)
    print(f"High tier over {len(r)} test weeks")
    print(table.to_string(float_format=lambda x: f"{x:.2f}"))

    print("\nTier confusion (rows = actual, columns = forecast)")
    print(pd.crosstab(r["actual_tier"], r["forecast_tier"]).reindex(index=TIERS, columns=TIERS, fill_value=0))

    cost = capacity_cost(r[FINAL_MODEL], typical)
    out = r[["week_end", "actual", FINAL_MODEL, "actual_tier", "forecast_tier"]].join(cost)
    num = out.select_dtypes("number").columns
    out[num] = out[num].round(1)
    print(f"\nForecast extra visits over the test year: {cost['extra_weekly_visits'].sum():,.0f}, "
          f"full cost ${cost['extra_cost'].sum():,.0f} at ${COST_PER_VISIT:.2f} a visit")

    out.index = out.index.date
    out["week_end"] = out["week_end"].dt.date
    out.to_csv(RISK_PATH, index_label="week_start")
    print(f"\nSaved {RISK_PATH}")
