import numpy as np
import pandas as pd
import pytest

from forecaster.data import SKUS, generate_demand, validate


def test_generate_is_deterministic():
    a = generate_demand(seed=42)
    b = generate_demand(seed=42)
    for sku in SKUS:
        pd.testing.assert_series_equal(a[sku], b[sku])


def test_shape_and_dates():
    data = generate_demand()
    assert list(data) == SKUS
    assert len(SKUS) == 10 and SKUS[0] == "SKU-01" and SKUS[-1] == "SKU-10"
    for series in data.values():
        assert len(series) == 730
        assert series.index[0] == pd.Timestamp("2024-01-01")
        assert series.index.freqstr == "D"


def test_values_non_negative_and_weekly_seasonal():
    series = generate_demand()["SKU-01"]
    assert (series >= 0).all()
    by_weekday = series.groupby(series.index.dayofweek).mean()
    # Saturday (5) and Tuesday (1) differ clearly: there is a weekly pattern.
    assert abs(by_weekday[5] - by_weekday[1]) > 5


def test_validate_accepts_generated_data():
    validate(generate_demand(), days=730)


def test_validate_rejects_nan():
    data = generate_demand()
    data["SKU-01"].iloc[10] = np.nan
    with pytest.raises(ValueError, match="NaN"):
        validate(data, days=730)


def test_validate_rejects_negative():
    data = generate_demand()
    data["SKU-02"].iloc[5] = -1.0
    with pytest.raises(ValueError, match="negative"):
        validate(data, days=730)


def test_validate_rejects_wrong_length():
    data = generate_demand()
    data["SKU-03"] = data["SKU-03"].iloc[:100]
    with pytest.raises(ValueError, match="days"):
        validate(data, days=730)
