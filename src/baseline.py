"""
Baseline forecasts on the test split: naive "same as the latest published week" vs ridge
regression with and without weather. Run from the repo root after extract_environment.py.
"""

import sqlite3
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error
from sklearn.model_selection import GridSearchCV, TimeSeriesSplit
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from features import build_features, FEATURE_COLS, TARGET, LATEST_URTI_LAG

WEATHER_FEATURES = [c for c in FEATURE_COLS if c.startswith(("total_rainfall", "avg_temp", "avg_humidity"))]
NO_WEATHER_FEATURES = [c for c in FEATURE_COLS if c not in WEATHER_FEATURES]

# Split dates fixed in decisions.md (Week 5)
TRAIN_END = "2025-08-31"
TEST_START = "2025-09-07"
TEST_END = "2026-09-05"

ALPHAS = np.logspace(-2, 3, 30)
LAG = f"urti_lag{LATEST_URTI_LAG}"  # the latest published URTI week

# ---------- Split ----------

def split(df):
    train = df[df.index <= TRAIN_END]
    test = df[(df.index >= TEST_START) & (df["week_end"] <= TEST_END)]
    return train, test

def published(df, forecast_week):
    """Rows whose URTI target is already published on the Sunday forecast_week starts."""
    return df[df.index <= pd.Timestamp(forecast_week) - pd.Timedelta(weeks=LATEST_URTI_LAG)]

# ---------- Model ----------

def fit_ridge(train, cols):
    """Alpha is chosen on train only, with time-ordered folds scored by MAE.
    The scaler sits inside the pipeline so each fold is scaled using its own training weeks.
    gap skips the week before each validation block, which wouldn't be published yet."""
    model = GridSearchCV(
        make_pipeline(StandardScaler(), Ridge()),
        {"ridge__alpha": ALPHAS},
        cv=TimeSeriesSplit(n_splits=5, gap=LATEST_URTI_LAG - 1),
        scoring="neg_mean_absolute_error",
    )
    return model.fit(train[cols], train[TARGET])

def fit_change(train, cols):
    """'Predict the change' (Sprint Day 5): ridge on URTI minus the latest published week, so the penalty pulls
    forecasts towards that week instead of the training average. Convert back to URTI with predict_level()."""
    return fit_ridge(train.assign(**{TARGET: train[TARGET] - train[LAG]}), cols)

def predict_level(model, X, change):
    """URTI forecasts for the rows of X; a change model's output is added to the latest published week."""
    pred = model.predict(X[model.feature_names_in_])
    return X[LAG].to_numpy() + pred if change else pred

# ---------- Main ----------

if __name__ == "__main__":
    conn = sqlite3.connect("data/environment.db")
    df = build_features(conn)
    conn.close()

    _, test = split(df)
    train = published(df, TEST_START)  # the last train week isn't published by the first test Sunday
    print(f"train: {len(train)} weeks ({train.index.min().date()} to {train.index.max().date()})")
    print(f"test:  {len(test)} weeks ({test.index.min().date()} to {test.index.max().date()})")

    models = {
        "ridge, no weather": fit_ridge(train, NO_WEATHER_FEATURES),
        "ridge, with weather": fit_ridge(train, FEATURE_COLS),
    }
    preds = {"naive (latest published)": test[f"urti_lag{LATEST_URTI_LAG}"]}
    for name, model in models.items():
        preds[name] = model.predict(test[model.feature_names_in_])

    print("\nTest MAE (avg daily URTI attendances)")
    for name, pred in preds.items():
        print(f"  {name:27s} {mean_absolute_error(test[TARGET], pred):6.1f}")

    for name, model in models.items():
        coefs = pd.Series(model.best_estimator_[-1].coef_, index=model.feature_names_in_)
        print(f"\n{name}: alpha = {model.best_params_['ridge__alpha']:.3g}, "
              f"coefficients (change in URTI per 1 SD of each feature):")
        print(coefs.reindex(coefs.abs().sort_values(ascending=False).index).round(1).to_string())
