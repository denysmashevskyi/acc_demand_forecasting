"""The two forecasting models behind one tiny interface: fit_predict(series, horizon) -> list[float].

- eco  -> SeasonalNaive: "same weekday last week". Almost no compute.
- full -> HoltWinters: exponential smoothing with trend + weekly seasonality, fitted on every request.
          More accurate, but clearly more CPU time (and therefore energy).
"""

import warnings

import numpy as np
import pandas as pd
from statsmodels.tsa.holtwinters import ExponentialSmoothing

SEASON = 7  # weekly seasonality in daily data


class SeasonalNaive:
    name = "seasonal_naive"

    def fit_predict(self, series: pd.Series, horizon: int) -> list[float]:
        last_week = series.to_numpy()[-SEASON:]
        return [float(last_week[i % SEASON]) for i in range(horizon)]


class HoltWinters:
    name = "holt_winters"

    def __init__(self, history_days: int = 365):
        # More history = more work per fit. This is the knob that makes "full" heavier.
        self.history_days = history_days

    def fit_predict(self, series: pd.Series, horizon: int) -> list[float]:
        history = series.to_numpy()[-self.history_days:]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # statsmodels warns about convergence details; not useful here
            fit = ExponentialSmoothing(history, trend="add", seasonal="add", seasonal_periods=SEASON).fit()
        forecast = np.clip(fit.forecast(horizon), 0, None)  # demand can't be negative
        return [float(v) for v in forecast]


def get_model(profile: str):
    if profile == "full":
        return HoltWinters()
    if profile == "eco":
        return SeasonalNaive()
    raise ValueError(f"unknown profile {profile!r}, expected 'full' or 'eco'")


def mape(actual, predicted) -> float:
    """Mean absolute percentage error, in percent."""
    actual = np.asarray(actual, dtype=float)
    predicted = np.asarray(predicted, dtype=float)
    return float(np.mean(np.abs((actual - predicted) / actual)) * 100)


def backtest(model, data: dict[str, pd.Series], holdout: int = 14) -> float:
    """Hide the last `holdout` days, forecast them, and return the mean MAPE over all SKUs."""
    errors = []
    for series in data.values():
        train, test = series.iloc[:-holdout], series.iloc[-holdout:]
        errors.append(mape(test, model.fit_predict(train, holdout)))
    return float(np.mean(errors))
