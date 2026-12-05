"""
Walk-forward evaluation on the test split: each test week is forecast by a model refit on
every week whose URTI was published by that Sunday (2 weeks back), with alpha re-chosen each time. Ridge either
predicts URTI directly (level) or its change from the latest published week (Sprint Day 5), each with and without
weather. Saves results/results.csv and a residual plot. Run from the repo root after extract_environment.py.
"""

import sqlite3
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")  # save to file, no window
import matplotlib.pyplot as plt

from baseline import split, published, fit_ridge, fit_change, predict_level, NO_WEATHER_FEATURES
from features import build_features, FEATURE_COLS, TARGET, LATEST_URTI_LAG
from risk import LOW_PCT, HIGH_PCT, FINAL_MODEL

RESULTS_PATH = Path("results/results.csv")
FIGURE_PATH = Path("docs/figures/walk_forward_residuals.png")

# name: (features, predicts the change from the latest published week?)
MODELS = {"ridge_no_weather": (NO_WEATHER_FEATURES, False), "ridge_weather": (FEATURE_COLS, False),
          "ridge_change_no_weather": (NO_WEATHER_FEATURES, True), "ridge_change": (FEATURE_COLS, True)}
NAMES = ["naive"] + list(MODELS)
LABELS = {"naive": "Naive (latest published week)", "ridge_no_weather": "Ridge level, no weather",
          "ridge_weather": "Ridge level, with weather", "ridge_change_no_weather": "Ridge change, no weather",
          "ridge_change": "Ridge change, with weather"}
TOP_PANEL = ["naive", "ridge_weather", "ridge_change"]  # the forecast panel shows these; error panels show all

# Reference palette slots 1-5 and chart ink (light mode); the final model keeps the green used everywhere else
COLORS = {"naive": "#2a78d6", "ridge_no_weather": "#eb6834", "ridge_weather": "#f2a600",
          "ridge_change_no_weather": "#ee7fac", "ridge_change": "#1baf7a"}
INK, INK_2, MUTED, GRID, BASELINE = "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7"

# ---------- Walk-forward ----------

def walk_forward(df, test, cols, change=False):
    """For each test week, refit on every week published by that Sunday (alpha re-chosen) and forecast it.
    Also returns that week's tier cut-offs: percentiles of the model's own fitted values on its training
    weeks, so the forecast is compared on the model's (shrunk) scale. Uses only data known that Sunday."""
    fit = fit_change if change else fit_ridge
    preds, alphas, cuts = {}, {}, {}
    for week in test.index:
        train = published(df, week)
        model = fit(train, cols)
        preds[week] = predict_level(model, test.loc[[week]], change)[0]
        alphas[week] = model.best_params_["ridge__alpha"]
        cuts[week] = np.percentile(predict_level(model, train, change), [LOW_PCT, HIGH_PCT])
    cuts = pd.DataFrame.from_dict(cuts, orient="index", columns=["low_cut", "high_cut"])
    return pd.Series(preds), pd.Series(alphas), cuts

# ---------- Metrics ----------

def summarise(results):
    actual = results["actual"]
    naive_abs = (actual - results["naive"]).abs()
    rows = {}
    for name in NAMES:
        err = actual - results[name]
        row = {"MAE": err.abs().mean(), "RMSE": np.sqrt((err ** 2).mean())}
        if name != "naive":
            gain = naive_abs - err.abs()  # positive = closer than naive that week
            row["weeks beating naive"] = int((gain > 0).sum())
            row["rough t vs naive"] = gain.mean() / (gain.std() / np.sqrt(len(gain)))
        rows[LABELS[name]] = row
    return pd.DataFrame(rows).T

# ---------- Plot ----------

def style(ax):
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.spines["bottom"].set_color(BASELINE)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(colors=MUTED, labelcolor=INK_2, length=0)

def plot_residuals(results, summary, path):
    fig, axes = plt.subplots(len(NAMES) + 1, 1, figsize=(10, 11.5), sharex=True,
                             gridspec_kw={"height_ratios": [2] + [1] * len(NAMES), "hspace": 0.5})

    ax = axes[0]
    ax.plot(results.index, results["actual"], color=INK, linewidth=2, label="Actual")
    for name in TOP_PANEL:
        ax.plot(results.index, results[name], color=COLORS[name], linewidth=1.5, label=LABELS[name])
    ax.set_title("Walk-forward forecasts vs actual URTI, test year", loc="left", color=INK, fontsize=12, pad=24)
    ax.set_ylabel("avg daily attendances", color=INK_2)
    ax.legend(frameon=False, ncol=4, loc="lower left", bbox_to_anchor=(0, 1.0), fontsize=9, labelcolor=INK_2)
    style(ax)

    # Errors share one y-scale so the three panels compare directly
    errors = {name: results["actual"] - results[name] for name in NAMES}
    lim = max(e.abs().max() for e in errors.values()) * 1.1
    for ax, name in zip(axes[1:], NAMES):
        ax.bar(results.index, errors[name], width=5, color=COLORS[name])
        ax.axhline(0, color=BASELINE, linewidth=1)
        ax.set_ylim(-lim, lim)
        ax.set_title(f"{LABELS[name]}: actual − forecast  (MAE {summary.loc[LABELS[name], 'MAE']:.0f})",
                     loc="left", color=INK, fontsize=10)
        style(ax)

    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150, bbox_inches="tight", facecolor="#fcfcfb")
    plt.close(fig)

# ---------- Main ----------

if __name__ == "__main__":
    conn = sqlite3.connect("data/environment.db")
    df = build_features(conn)
    conn.close()

    _, test = split(df)
    results = pd.DataFrame({"week_end": test["week_end"], "actual": test[TARGET],
                            "naive": test[f"urti_lag{LATEST_URTI_LAG}"]})
    alphas, cuts = {}, {}
    for name, (cols, change) in MODELS.items():
        results[name], alphas[name], cuts[name] = walk_forward(df, test, cols, change)

    summary = summarise(results)
    print(f"Walk-forward over {len(results)} test weeks ({results.index.min().date()} to {results.index.max().date()})\n")
    print(summary.round(2).to_string())

    for name, a in alphas.items():
        print(f"\n{LABELS[name]} alpha: min {a.min():.3g}, median {a.median():.3g}, max {a.max():.3g}, "
              f"{a.nunique()} distinct values over {len(a)} weeks")

    winner = summary["MAE"].idxmin()
    print(f"\nFinal model (lowest walk-forward MAE, rule in decisions.md): {winner}")

    final = {label: name for name, label in LABELS.items()}[winner]
    if final != FINAL_MODEL:
        print(f"Warning: {final} now has the lowest MAE, but risk.py, haze.py and forecast.py use {FINAL_MODEL}")
    out = results.join(cuts[final]).reset_index()  # risk.py tiers the final model's forecasts with these
    out[["actual"] + NAMES + ["low_cut", "high_cut"]] = out[["actual"] + NAMES + ["low_cut", "high_cut"]].round(1)
    for col in ["week_start", "week_end"]:
        out[col] = out[col].dt.date
    RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(RESULTS_PATH, index=False)
    plot_residuals(results, summary, FIGURE_PATH)
    print(f"\nSaved {RESULTS_PATH} and {FIGURE_PATH}")
