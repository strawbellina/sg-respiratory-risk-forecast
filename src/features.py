"""
Feature engineering: one row per bulletin week with URTI lags 2-3, weather lags 1-2, seasonal
terms and school closures. Saved to the weekly_features table for modelling.
Run from the repo root after extract_environment.py.
"""

import sqlite3
import pandas as pd

from calendar_features import school_closed_days, seasonal_terms

# Forecasts are made on the Sunday a week starts. CDA publishes a week's bulletin about 5 days
# after it ends (Oct 11-17 came out Oct 22), so the latest published URTI week is 2 weeks back.
# data.gov.sg weather is real-time, so last week's weather is already available.
LATEST_URTI_LAG = 2
URTI_LAGS = [2, 3]
WEATHER_LAGS = [1, 2]
WEATHER_COLS = ["total_rainfall", "avg_temp", "avg_humidity"]  # PSI excluded, see decisions.md
TARGET = "urti_cases"
FEATURE_COLS = (
    [f"urti_lag{k}" for k in URTI_LAGS]
    + [f"{col}_lag{k}" for col in WEATHER_COLS for k in WEATHER_LAGS]
    + ["season_sin", "season_cos", "school_closed_days"]
)

# ---------- Loading ----------

def load_weekly(conn):
    """Every URTI week, with weather where all 7 days have rainfall, temperature and humidity.
    Built from the daily tables rather than weekly_merged, so missing PSI days don't drop a week."""
    df = pd.read_sql(f"""
        WITH daily AS (
            SELECT r.date, r.daily_total_rainfall, t.daily_avg_temp, h.daily_avg_humidity
            FROM daily_rainfall r
            JOIN daily_temperature t ON t.date = r.date
            JOIN daily_humidity h    ON h.date = r.date
        ),
        weekly_weather AS (
            SELECT u.week_start,
                   ROUND(SUM(d.daily_total_rainfall), 2) AS total_rainfall,
                   ROUND(AVG(d.daily_avg_temp), 2)       AS avg_temp,
                   ROUND(AVG(d.daily_avg_humidity), 2)   AS avg_humidity
            FROM urti_cases u
            JOIN daily d ON d.date BETWEEN u.week_start AND u.week_end
            GROUP BY u.week_start
            HAVING COUNT(d.date) = 7
        )
        SELECT u.week_start,
               u."Acute Upper Respiratory Tract infections" AS {TARGET},
               {", ".join(f"w.{col}" for col in WEATHER_COLS)}
        FROM urti_cases u
        LEFT JOIN weekly_weather w ON w.week_start = u.week_start
        ORDER BY u.week_start
    """, conn, parse_dates=["week_start"]).set_index("week_start")

    # Reindex onto a full weekly calendar so shift(k) always means k weeks back,
    # even if a bulletin week were ever missing.
    full = pd.date_range(df.index.min(), df.index.max(), freq="W-SUN", name="week_start")
    return df.reindex(full)

# ---------- Features ----------

def add_features(df):
    out = df.copy()
    for k in URTI_LAGS:
        out[f"urti_lag{k}"] = out[TARGET].shift(k)
    for k in WEATHER_LAGS:
        for col in WEATHER_COLS:
            out[f"{col}_lag{k}"] = out[col].shift(k)
    out = out.join(seasonal_terms(out.index))
    out["school_closed_days"] = [school_closed_days(w) for w in out.index]
    return out

def build_features(conn):
    """Target + features only; same-week weather is dropped since it isn't known at forecast time."""
    df = add_features(load_weekly(conn))
    df = df[[TARGET] + FEATURE_COLS].dropna()
    df.insert(0, "week_end", df.index + pd.Timedelta(days=6))
    return df

# ---------- Main ----------

if __name__ == "__main__":
    conn = sqlite3.connect("data/environment.db")
    features = build_features(conn).reset_index()
    for col in ["week_start", "week_end"]:
        features[col] = features[col].dt.date  # ISO text, matching the other tables
    features.to_sql("weekly_features", conn, if_exists="replace", index=False)
    print(conn.execute("SELECT COUNT(*), MIN(week_start), MAX(week_start) FROM weekly_features").fetchone())
    conn.close()
