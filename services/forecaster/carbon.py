"""Carbon accounting per request.

Energy E (kWh) is measured with CodeCarbon task tracking (or a fake meter in tests).
Carbon intensity I (gCO2/kWh) comes from the carbon-signal service.

    gCO2e per request       = E * I                (operational, location-based)
    SCI per request (R = 1) = E * I + M            (M = embodied share, a constant proxy)

E*I is already in grams: kWh * (g/kWh) = g.
We ignore CodeCarbon's own "emissions" value because it uses a country average, not our live signal.
"""

import threading
import time
from collections import deque

import requests

# Embodied carbon per request (proxy, see ADR 3): a server with ~1200 kgCO2e embodied, 4-year life,
# 32 cores, ~0.1 s on one core per request  ->  1.2e6 g / 1.26e8 s / 32 * 0.1 s ~= 3e-5 g.
EMBODIED_G_PER_REQUEST = 3e-5


def gco2e(energy_kwh: float, intensity: float) -> float:
    return energy_kwh * intensity


def sci_per_request(energy_kwh: float, intensity: float, embodied_g: float = EMBODIED_G_PER_REQUEST) -> float:
    return gco2e(energy_kwh, intensity) + embodied_g


class _Meter:
    """Base class: measure(fn) runs fn and returns (result, energy_kwh).

    CodeCarbon can only track ONE task at a time, so measurements are serialised with a lock.
    FastAPI runs our sync endpoints in a thread pool, so this lock matters.
    """

    def __init__(self):
        self._lock = threading.Lock()

    def measure(self, fn):
        with self._lock:
            return self._measure(fn)

    def stop(self):
        pass


class FakeMeter(_Meter):
    """Used in unit tests: a fixed energy per call, no hardware or CodeCarbon needed."""

    def __init__(self, kwh_per_call: float = 1e-6):
        super().__init__()
        self.kwh_per_call = kwh_per_call

    def _measure(self, fn):
        return fn(), self.kwh_per_call


class CodeCarbonMeter(_Meter):
    """Real meter: one CodeCarbon tracker for the whole process, one 'task' per request."""

    def __init__(self, profile: str):
        super().__init__()
        from codecarbon import EmissionsTracker  # imported here so unit tests don't need it

        self.tracker = EmissionsTracker(
            project_name=f"greencast-{profile}",
            save_to_file=False,
            tracking_mode="process",
            measure_power_secs=1,
            log_level="error",
        )
        self.tracker.start()

    def _measure(self, fn):
        self.tracker.start_task("forecast")
        try:
            result = fn()
        finally:
            data = self.tracker.stop_task()
            # CodeCarbon keeps every finished task in memory; we already have its data, so drop it.
            self.tracker._tasks.clear()
        energy_kwh = data.energy_consumed if data is not None else 0.0
        return result, energy_kwh

    def stop(self):
        self.tracker.stop()


def _fetch_intensity(url: str) -> float:
    return float(requests.get(url, timeout=1).json()["gco2_per_kwh"])


class IntensityCache:
    """Current grid intensity from carbon-signal, cached for `ttl` seconds.

    If the signal is unreachable we keep using the last known value (or `default`),
    so forecasts keep working; carbon numbers are then slightly stale.
    """

    def __init__(self, url: str, ttl: float = 3.0, default: float = 300.0, fetch=None):
        self.url = url
        self.ttl = ttl
        self.value = default
        self.fetched_at = None
        self.fetch = fetch or (lambda: _fetch_intensity(self.url))

    def get(self) -> float:
        now = time.monotonic()
        if self.fetched_at is None or now - self.fetched_at >= self.ttl:
            try:
                self.value = self.fetch()
            except Exception:
                pass  # keep the last known value
            self.fetched_at = now
        return self.value


class RollingAverage:
    """Mean of the last `size` values (used for the SCI-per-request gauge)."""

    def __init__(self, size: int = 50):
        self.values = deque(maxlen=size)

    def add(self, x: float) -> float:
        self.values.append(x)
        return sum(self.values) / len(self.values)
