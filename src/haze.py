"""
Haze case study: forecast the haze holdout (2026-09-13 onwards) the same way as the test year, then compare
errors in haze and post-haze weeks with the 52 test-year weeks. The model has no PSI, so if haze raises URTI the
errors (actual - forecast) should be unusually positive. Descriptive only: 7 haze weeks.
Run from the repo root after evaluate.py and merge_weekly.py. See decisions.md (Week 5 rule, Sprint Day 2).
"""

import sqlite3
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from baseline import published, TEST_START
from features import build_features, TARGET, LATEST_URTI_LAG
from evaluate import walk_forward, style, COLORS, LABELS, INK, INK_2, MUTED, BASELINE, MODELS as EVAL_MODELS
from risk import assign_tier, actual_cutoffs, FINAL_MODEL

HAZE_START = "2026-09-13"
HAZE_PSI = 100          # weekly max PSI above this = haze week (Week 5 rule)
POST_HAZE_WEEKS = 2
# MOH Haze Subsidy Scheme: all polyclinics (any citizen, <= $10) + participating GPs (children, elderly, lower income).
# Covers URTI. Start: MOH press release 11 Oct 2026. End: HealthHub, deactivated with effect from 12 Nov 2026.
SUBSIDY_START = pd.Timestamp("2026-10-12")
SUBSIDY_END = pd.Timestamp("2026-11-12")

RESULTS_PATH = Path("results/results.csv")
HAZE_PATH = Path("results/haze.csv")
FIGURE_PATH = Path("docs/figures/haze_case_study.png")
MODELS = ["naive", FINAL_MODEL]
GROUP_ORDER = ["Haze, before subsidy", "Haze, subsidy active", "Haze, all", "Post-haze", "Normal"]

# ---------- Labels ----------

def label_weeks(max_psi, week_end):
    """One episode runs from the first to the last haze week, gap weeks included (user's reading of the rule).
    Post-haze = the 2 weeks after the episode; anything later is normal."""
    haze = max_psi > HAZE_PSI
    first, last = haze[haze].index.min(), haze[haze].index.max()
    in_episode = (max_psi.index >= first) & (max_psi.index <= last)
    post = (max_psi.index > last) & (max_psi.index <= last + pd.Timedelta(weeks=POST_HAZE_WEEKS))
    group = np.select([in_episode & (week_end >= SUBSIDY_START), in_episode, post],
                      ["Haze, subsidy active", "Haze, before subsidy", "Post-haze"], "Normal")
    return pd.Series(group, index=max_psi.index)

# ---------- Summary ----------

def group_summary(holdout, test):
    rows = {}
    groups = {g: holdout[holdout["group"] == g] for g in GROUP_ORDER if g != "Haze, all"}
    groups["Haze, all"] = holdout[holdout["group"].str.startswith("Haze")]
    groups["Test year (reference)"] = test
    for name, g in groups.items():
        row = {"weeks": len(g)}
        for m in MODELS:
            err = g["actual"] - g[m]
            row[f"{m} MAE"] = err.abs().mean()
            row[f"{m} mean error"] = err.mean()
        rows[name] = row
    return pd.DataFrame(rows).T.reindex(GROUP_ORDER + ["Test year (reference)"])

# ---------- Plot ----------

def plot_haze(h, path):
    fig, (ax, ax_psi) = plt.subplots(2, 1, figsize=(10, 6.5), sharex=True,
                                     gridspec_kw={"height_ratios": [2, 1], "hspace": 0.35})
    haze = h[h["group"].str.startswith("Haze")]
    for a in (ax, ax_psi):
        # shade the haze episode as whole Sun-Sat weeks
        a.axvspan(haze.index.min(), haze.index.max() + pd.Timedelta(days=7), color="#ece9e0", zorder=0)
        for d in (SUBSIDY_START, SUBSIDY_END):
            a.axvline(d, color=MUTED, linestyle="--", linewidth=1)

    mid = h.index + pd.Timedelta(days=3)  # plot each week at its midpoint
    ax.plot(mid, h["actual"], color=INK, linewidth=2, marker="o", markersize=4, label="Actual")
    for m in MODELS:
        ax.plot(mid, h[m], color=COLORS[m], linewidth=1.5, marker="o", markersize=4, label=LABELS[m])
    ax.set_title("Haze holdout: forecasts vs actual URTI", loc="left", color=INK, fontsize=12)
    ax.set_ylabel("avg daily attendances", color=INK_2)
    ax.text(haze.index.min() + pd.Timedelta(days=1), 0.97, "haze episode", transform=ax.get_xaxis_transform(),
            color=INK_2, fontsize=9, va="top")
    ax.text(SUBSIDY_START + pd.Timedelta(days=1), 0.05, "Haze Subsidy\nScheme from 12 Oct",
            transform=ax.get_xaxis_transform(), color=INK_2, fontsize=8, va="bottom")
    ax.text(SUBSIDY_END + pd.Timedelta(days=1), 0.05, "scheme ends\n12 Nov",
            transform=ax.get_xaxis_transform(), color=INK_2, fontsize=8, va="bottom")
    ax.legend(frameon=False, ncol=3, loc="upper left", bbox_to_anchor=(0, -0.06), fontsize=9, labelcolor=INK_2)
    style(ax)

    ax_psi.bar(mid, h["max_psi"], width=5, color=MUTED)
    ax_psi.axhline(HAZE_PSI, color=INK_2, linewidth=1)
    ax_psi.text(SUBSIDY_END - pd.Timedelta(days=2), HAZE_PSI + 4, "100 (Unhealthy)", color=INK_2,
                fontsize=8, ha="right", va="bottom")
    ax_psi.set_title("Weekly max of daily PSI", loc="left", color=INK, fontsize=10)
    style(ax_psi)

    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150, bbox_inches="tight", facecolor="#fcfcfb")
    plt.close(fig)

# ---------- Main ----------

if __name__ == "__main__":
    conn = sqlite3.connect("data/environment.db")
    df = build_features(conn)
    psi = pd.read_sql("SELECT week_start, max_psi FROM weekly_merged", conn,
                      parse_dates=["week_start"]).set_index("week_start")["max_psi"]
    conn.close()

    holdout_X = df[df.index >= HAZE_START]
    h = pd.DataFrame({"week_end": holdout_X["week_end"], "actual": holdout_X[TARGET],
                      "naive": holdout_X[f"urti_lag{LATEST_URTI_LAG}"], "max_psi": psi.reindex(holdout_X.index)})
    h[FINAL_MODEL], _, cuts = walk_forward(df, holdout_X, *EVAL_MODELS[FINAL_MODEL])
    h = h.join(cuts)
    h["group"] = label_weeks(h["max_psi"], h["week_end"])

    # Each week's error ranked within the test year's errors (share of test weeks with a smaller signed error)
    test = pd.read_csv(RESULTS_PATH, parse_dates=["week_start"]).set_index("week_start")
    for m in MODELS:
        h[f"{m}_error"] = h["actual"] - h[m]
        test_err = test["actual"] - test[m]
        h[f"{m}_error_pctile"] = [(test_err < e).mean() * 100 for e in h[f"{m}_error"]]

    # Tiers: Day 1 rule, unchanged
    low, high = actual_cutoffs(published(df, TEST_START)[TARGET])
    h["actual_tier"] = assign_tier(h["actual"], low, high).values
    h["forecast_tier"] = assign_tier(h[FINAL_MODEL], h["low_cut"], h["high_cut"]).values

    print(f"Haze holdout: {len(h)} weeks ({h.index.min().date()} to {h.index.max().date()})\n")
    cols = ["week_end", "max_psi", "group", "actual", "naive", FINAL_MODEL,
            f"{FINAL_MODEL}_error", f"{FINAL_MODEL}_error_pctile", "actual_tier", "forecast_tier"]
    print(h[cols].round({c: 1 for c in h.select_dtypes("number").columns}).to_string())
    print("\nErrors = actual - forecast (positive = under-forecast)")
    print(group_summary(h, test).round(1).to_string())

    out = h.round({c: 1 for c in h.select_dtypes("number").columns})
    out.index = out.index.date
    out["week_end"] = pd.to_datetime(out["week_end"]).dt.date
    HAZE_PATH.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(HAZE_PATH, index_label="week_start")
    plot_haze(h, FIGURE_PATH)
    print(f"\nSaved {HAZE_PATH} and {FIGURE_PATH}")
