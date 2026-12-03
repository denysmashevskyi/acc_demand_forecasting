"""Simulated grid carbon intensity (gCO2/kWh). Pure logic, no web code, so it is easy to test.

Scripted mode = a compressed "day": a clean phase (~100 g/kWh, think lots of wind/solar), then a dirty
phase (~450 g/kWh, think gas/coal), each `phase_s` seconds long, plus a small wave and noise.
Manual mode = a fixed value set by /spike, /clean or /set (for demos and tests).
Same idea as the price phases in the course exercise 10 price_simulator.py.
"""

import math

LOW = 100.0
HIGH = 450.0
WAVE = 20.0  # amplitude of the slow wave on top of the phase level


def scripted_intensity(elapsed_s: float, phase_s: float = 180, low: float = LOW, high: float = HIGH,
                       noise: float = 0.0) -> float:
    in_low_phase = (elapsed_s % (2 * phase_s)) < phase_s
    base = low if in_low_phase else high
    wave = WAVE * math.sin(elapsed_s / 30)
    return round(max(0.0, base + wave + noise), 1)


class Signal:
    def __init__(self, phase_s: float = 180):
        self.phase_s = phase_s
        self.mode = "scripted"
        self.value = LOW

    def tick(self, elapsed_s: float, noise: float = 0.0) -> float:
        """Called every 2 s by the background loop. Manual values are kept until /auto."""
        if self.mode == "scripted":
            self.value = scripted_intensity(elapsed_s, self.phase_s, noise=noise)
        return self.value

    def spike(self):
        self.set(HIGH)

    def clean(self):
        self.set(LOW)

    def set(self, value: float):
        if value < 0:
            raise ValueError("carbon intensity cannot be negative")
        self.mode = "manual"
        self.value = value

    def auto(self):
        self.mode = "scripted"
