import threading
import time

import pytest

from forecaster.carbon import (
    EMBODIED_G_PER_REQUEST,
    FakeMeter,
    IntensityCache,
    RollingAverage,
    gco2e,
    sci_per_request,
)


def test_gco2e_is_energy_times_intensity():
    # 0.001 kWh at 400 g/kWh = 0.4 g
    assert gco2e(0.001, 400) == pytest.approx(0.4)


def test_sci_adds_embodied_share():
    assert sci_per_request(0.001, 400) == pytest.approx(0.4 + EMBODIED_G_PER_REQUEST)
    assert sci_per_request(0.001, 400, embodied_g=0.0) == pytest.approx(0.4)


def test_fake_meter_returns_result_and_energy():
    result, kwh = FakeMeter(kwh_per_call=2e-6).measure(lambda: 42)
    assert result == 42
    assert kwh == 2e-6


def test_meter_is_serialised():
    """CodeCarbon allows only one active task, so measure() must never overlap."""
    meter = FakeMeter()
    active = 0
    overlaps = []

    def work():
        nonlocal active
        active += 1
        overlaps.append(active)
        time.sleep(0.01)
        active -= 1

    threads = [threading.Thread(target=meter.measure, args=(work,)) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert max(overlaps) == 1


def test_intensity_cache_uses_ttl():
    calls = []

    def fetch():
        calls.append(1)
        return 123.0

    cache = IntensityCache("http://unused", ttl=60, fetch=fetch)
    assert cache.get() == 123.0
    assert cache.get() == 123.0
    assert len(calls) == 1


def test_intensity_cache_falls_back_to_last_value():
    values = iter([250.0])

    def fetch():
        try:
            return next(values)
        except StopIteration:
            raise ConnectionError("signal down")

    cache = IntensityCache("http://unused", ttl=0, default=300.0, fetch=fetch)
    assert cache.get() == 250.0
    assert cache.get() == 250.0  # signal down -> keep last known value


def test_intensity_cache_uses_default_when_never_reached():
    def fetch():
        raise ConnectionError("signal down")

    assert IntensityCache("http://unused", ttl=0, default=300.0, fetch=fetch).get() == 300.0


def test_rolling_average_window():
    avg = RollingAverage(size=3)
    assert avg.add(1) == 1
    assert avg.add(2) == 1.5
    assert avg.add(3) == 2
    assert avg.add(10) == 5  # window is now 2, 3, 10
