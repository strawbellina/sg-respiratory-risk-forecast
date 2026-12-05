"""
Leakage checks: the model must never use URTI that wouldn't be published on forecast day (CDA publishes about
5 days after a week ends, so on a Sunday the latest URTI is 2 weeks back). Uses small synthetic data, so it runs
without the database.

Run from the repo root:  python tests/test_no_leakage.py   (or python -m pytest tests, if pytest is installed)
"""

import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from baseline import published, predict_level
from features import add_features, URTI_LAGS, WEATHER_LAGS, WEATHER_COLS, FEATURE_COLS, TARGET, LATEST_URTI_LAG
from forecast import forecast_week

WEEKS = pd.date_range("2025-01-05", periods=20, freq="W-SUN", name="week_start")

def synthetic_weekly(n_urti=20, n_weather=20):
    """URTI = 1000 + week number, so a value identifies its week. NaN after the last published week."""
    df = pd.DataFrame(index=WEEKS)
    df[TARGET] = [1000.0 + i if i < n_urti else np.nan for i in range(len(WEEKS))]
    for j, col in enumerate(WEATHER_COLS):
        df[col] = [10.0 * (j + 1) + i if i < n_weather else np.nan for i in range(len(WEEKS))]
    return df

def test_lag_settings_respect_publication_delay():
    assert min(URTI_LAGS) >= LATEST_URTI_LAG == 2
    assert min(WEATHER_LAGS) >= 1  # weather is real-time, but the forecast week's own weather isn't known yet

def test_urti_features_are_at_least_two_weeks_old():
    feats = add_features(synthetic_weekly())
    for i, week in enumerate(WEEKS):
        for k in URTI_LAGS:
            value = feats.loc[week, f"urti_lag{k}"]
            if i >= k:
                assert value == 1000.0 + i - k, f"urti_lag{k} at {week.date()} isn't from {k} weeks back"
            else:
                assert np.isnan(value)

def test_training_excludes_unpublished_weeks():
    df = synthetic_weekly()
    for week in WEEKS[5:]:
        train = published(df, week)
        assert train.index.max() == week - pd.Timedelta(weeks=LATEST_URTI_LAG)
        assert (train.index < week - pd.Timedelta(weeks=1)).all()  # last week's URTI isn't out yet

def test_forecast_week_needs_published_urti_and_complete_weather():
    # Weather up to the same week as URTI: limited by weather (next week)
    raw = synthetic_weekly(n_urti=10, n_weather=10)
    assert forecast_week(raw) == WEEKS[9] + pd.Timedelta(weeks=1)
    # Weather a week ahead of URTI (the normal Sunday case): limited by URTI (2 weeks after the latest published)
    raw = synthetic_weekly(n_urti=10, n_weather=11)
    assert forecast_week(raw) == WEEKS[9] + pd.Timedelta(weeks=LATEST_URTI_LAG)
    # Even with more weather, never further than URTI allows
    raw = synthetic_weekly(n_urti=10, n_weather=15)
    assert forecast_week(raw) == WEEKS[9] + pd.Timedelta(weeks=LATEST_URTI_LAG)

def test_change_model_adds_back_the_latest_published_week():
    # A change model's output is added to urti_lag2 (published), never to the unpublished same-week URTI
    class Constant:
        feature_names_in_ = np.array(FEATURE_COLS)
        def predict(self, X):
            return np.full(len(X), 5.0)
    feats = add_features(synthetic_weekly()).dropna()
    level = predict_level(Constant(), feats, change=True)
    assert np.allclose(level, feats[f"urti_lag{LATEST_URTI_LAG}"] + 5.0)
    assert np.allclose(predict_level(Constant(), feats, change=False), 5.0)

if __name__ == "__main__":
    tests = [f for name, f in dict(globals()).items() if name.startswith("test_")]
    for t in tests:
        t()
        print(f"passed: {t.__name__}")
