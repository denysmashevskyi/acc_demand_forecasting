"""The controller's decision rule, as a pure function (no Kubernetes, no HTTP) so it is easy to test.

Hysteresis: two thresholds (HIGH > LOW) and N consecutive readings, so the system does not flap
back and forth when intensity hovers around one value.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Thresholds:
    high: float = 300.0  # gCO2/kWh: above this the grid is "dirty" -> eco
    low: float = 200.0  # gCO2/kWh: below this the grid is "clean" -> full
    n: int = 2  # how many consecutive readings must agree


def decide(current: str, recent: list[float], cfg: Thresholds) -> str:
    """Return the profile that should be active: 'full' or 'eco'."""
    last = recent[-cfg.n:]
    if len(last) < cfg.n:
        return current  # not enough data yet
    if current == "full" and all(v > cfg.high for v in last):
        return "eco"
    if current == "eco" and all(v < cfg.low for v in last):
        return "full"
    return current
