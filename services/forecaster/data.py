"""Synthetic demand data: deterministic, generated in memory at startup.

Each SKU gets a daily series = base level + linear trend + weekly pattern + noise.
The same seed always gives the same data, so tests and demos are reproducible.
"""

import numpy as np
import pandas as pd

SKUS = [f"SKU-{i:02d}" for i in range(1, 11)]
DAYS = 730  # ~2 years
START = "2024-01-01"


def generate_demand(days: int = DAYS, seed: int = 42, start: str = START) -> dict[str, pd.Series]:
    rng = np.random.default_rng(seed)
    dates = pd.date_range(start, periods=days, freq="D")
    t = np.arange(days)
    data = {}
    for sku in SKUS:
        base = rng.uniform(50, 150)  # average units per day
        trend = rng.uniform(-0.02, 0.05) * t  # slow growth or decline
        weekly = rng.uniform(10, 30) * np.sin(2 * np.pi * t / 7)  # weekday pattern
        noise = rng.normal(0, 5, days)
        values = np.clip(base + trend + weekly + noise, 0, None)  # demand can't be negative
        data[sku] = pd.Series(values, index=dates, name=sku)
    return data


def validate(data: dict[str, pd.Series], days: int = DAYS) -> None:
    """Basic data-quality checks; raises ValueError if the data is unusable."""
    for sku, series in data.items():
        if len(series) != days:
            raise ValueError(f"{sku}: expected {days} days, got {len(series)}")
        if series.isna().any():
            raise ValueError(f"{sku}: contains NaN values")
        if (series < 0).any():
            raise ValueError(f"{sku}: contains negative demand")
