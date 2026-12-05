"""
Experiment: does correcting ridge's low lean help? (Sprint Day 5, see decisions.md)
The final model under-forecast in 67% of test weeks (mean error +68), worst in high weeks. Two variants are compared
with the current model under the same walk-forward setup, using only data published by each Sunday:
  V0  current: ridge predicts URTI
  V1  rolling bias correction: V0 + the mean of V0's last 8 published errors (weeks up to forecast week - 2)
  V2  predict the change: ridge predicts URTI minus the latest published week; forecast = that week + the change
Decision rule, fixed before running: adopt a variant only if, on the 52 test weeks, its MAE is below V0's, its mean
error is closer to 0, and its high tier catches at least as many high weeks without more false alarms.
The 10 later weeks (haze and after) are reported as well. Run from the repo root after evaluate.py.
Outcome: V2 met the rule and became the final model (ridge_change in evaluate.py); V1 failed on MAE.
"""

import sqlite3
from pathlib import Path
import numpy as np
import pandas as pd

from baseline import split, published, fit_ridge, fit_change, predict_level, TEST_START
from features import build_features, FEATURE_COLS, TARGET, LATEST_URTI_LAG
from risk import assign_tier, actual_cutoffs, evaluate_high_tier, LOW_PCT, HIGH_PCT

OUT_PATH = Path("results/bias_variants.csv")
BIAS_WINDOW = 8  # published errors averaged for V1
VARIANTS = ["v0_current", "v1_bias_corrected", "v2_change"]

def walk_forward(df, weeks):
    """V0 and V2 forecasts, plus each one's own-scale tier cut-offs (percentiles of its fitted values on its
    training weeks, as in evaluate.py)."""
    rows = {}
    for week in weeks:
        train = published(df, week)
        x = df.loc[[week]]
        m0 = fit_ridge(train, FEATURE_COLS)
        m2 = fit_change(train, FEATURE_COLS)
        fit0 = predict_level(m0, train, change=False)
        fit2 = predict_level(m2, train, change=True)
        rows[week] = {
            "v0_current": predict_level(m0, x, change=False)[0],
            "v2_change": predict_level(m2, x, change=True)[0],
            **dict(zip(["v0_low_cut", "v0_high_cut"], np.percentile(fit0, [LOW_PCT, HIGH_PCT]))),
            **dict(zip(["v2_low_cut", "v2_high_cut"], np.percentile(fit2, [LOW_PCT, HIGH_PCT]))),
        }
    return pd.DataFrame.from_dict(rows, orient="index")

def add_bias_correction(out, df):
    """V1 = V0 + mean V0 error over the last BIAS_WINDOW weeks already published on that Sunday.
    Its cut-offs shift by the same amount, so the tier compares like with like."""
    err = df[TARGET] - out["v0_current"]
    bias = {}
    for week in out.index:
        known = err[(err.index <= week - pd.Timedelta(weeks=LATEST_URTI_LAG))].dropna().tail(BIAS_WINDOW)
        bias[week] = known.mean() if len(known) == BIAS_WINDOW else np.nan
    out["v1_bias"] = pd.Series(bias)
    out["v1_bias_corrected"] = out["v0_current"] + out["v1_bias"]
    out["v1_low_cut"] = out["v0_low_cut"] + out["v1_bias"]
    out["v1_high_cut"] = out["v0_high_cut"] + out["v1_bias"]
    return out

def score(r, high):
    is_high = r["actual"] > high
    rows = {}
    for v in VARIANTS:
        key = v.split("_")[0]
        e = r["actual"] - r[v]
        own = evaluate_high_tier(is_high, assign_tier(r[v], r[f"{key}_low_cut"], r[f"{key}_high_cut"]) == "high", r[v])
        fixed = evaluate_high_tier(is_high, r[v] > high, r[v])
        rows[v] = {"MAE": e.abs().mean(), "mean error": e.mean(), "% under-forecast": (e > 0).mean() * 100,
                   "high weeks": own["high weeks"],
                   "caught (own-scale)": own["caught"], "false alarms (own-scale)": own["false alarms"],
                   "caught (fixed cut-off)": fixed["caught"], "false alarms (fixed cut-off)": fixed["false alarms"]}
    return pd.DataFrame(rows).T

if __name__ == "__main__":
    conn = sqlite3.connect("data/environment.db")
    df = build_features(conn)
    conn.close()

    _, test = split(df)
    later = df[df.index > test.index.max()]
    # Start early enough that V1 has 8 published errors by the first test Sunday
    warmup = df[df.index < TEST_START].index[-(BIAS_WINDOW + LATEST_URTI_LAG - 1):]
    weeks = warmup.append(test.index).append(later.index)

    out = add_bias_correction(walk_forward(df, weeks), df)
    out.insert(0, "actual", df.loc[out.index, TARGET])
    out.insert(1, "period", np.select([out.index < TEST_START, out.index.isin(test.index)],
                                      ["warm-up", "test"], "later"))

    _, high = actual_cutoffs(published(df, TEST_START)[TARGET])
    for period, n in [("test", len(test)), ("later", len(later))]:
        print(f"\n{period} weeks ({n}), high = actual above {high:.0f}")
        print(score(out[out["period"] == period], high).round(1).to_string())

    num = out.select_dtypes("number").columns
    out[num] = out[num].round(1)
    out.index = out.index.date
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(OUT_PATH, index_label="week_start")
    print(f"\nSaved {OUT_PATH}")
