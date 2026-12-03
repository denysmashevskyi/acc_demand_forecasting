import math

import pandas as pd
import pytest

from forecaster.data import generate_demand
from forecaster.models import HoltWinters, SeasonalNaive, backtest, get_model, mape


def _series(values):
    return pd.Series(values, index=pd.date_range("2024-01-01", periods=len(values), freq="D"), dtype=float)


def test_seasonal_naive_repeats_same_weekday_last_week():
    series = _series(range(1, 22))  # 1..21, three weeks
    model = SeasonalNaive()
    # Next day (day 22) is the same weekday as day 15 -> value 15.
    assert model.fit_predict(series, horizon=1) == [15.0]
    # 9 days ahead wraps around the last week: days 15..21 then 15, 16.
    assert model.fit_predict(series, horizon=9) == [15, 16, 17, 18, 19, 20, 21, 15, 16]


def test_holt_winters_returns_horizon_finite_non_negative_values():
    series = generate_demand()["SKU-01"]
    result = HoltWinters().fit_predict(series, horizon=7)
    assert len(result) == 7
    assert all(math.isfinite(v) and v >= 0 for v in result)


def test_model_names():
    assert SeasonalNaive().name == "seasonal_naive"
    assert HoltWinters().name == "holt_winters"


def test_mape():
    assert mape([100, 200], [110, 180]) == pytest.approx(10.0)


def test_get_model_maps_profiles():
    assert isinstance(get_model("full"), HoltWinters)
    assert isinstance(get_model("eco"), SeasonalNaive)
    with pytest.raises(ValueError):
        get_model("turbo")


def test_holt_winters_is_more_accurate_than_seasonal_naive():
    data = generate_demand()
    assert backtest(HoltWinters(), data) < backtest(SeasonalNaive(), data)
