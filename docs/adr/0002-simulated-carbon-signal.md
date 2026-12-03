# ADR 2: Simulated carbon-intensity signal with manual override and hysteresis

**Status:** accepted · **Date:** 2026-12-03

## Context
The system needs an environmental signal to react to. The course asks for a *simulated* signal. The demo and CI must be able to trigger a change on demand, and the system must not flap when the value hovers around one threshold.

## Decision
- `carbon-signal` is adapted from the course's `price_simulator.py`: a FastAPI app with a 2 s background loop, a `deque` history, `/status`, `/history` and an HTML dashboard.
- **Scripted mode:** a compressed day of alternating clean (~100 gCO₂/kWh) and dirty (~450) phases of `PHASE_SECONDS` = 180 s, plus a slow sine wave and noise.
- **Manual mode:** `/spike` (450), `/clean` (100), `/set?value=` and `/auto`. They are GET endpoints, so they work from a browser and from `Invoke-RestMethod`.
- **Hysteresis in the controller:** switch to eco when intensity > HIGH (300) for N = 2 consecutive polls; back to full when < LOW (200) for N = 2 polls. Values come from the ConfigMap `greencast-config`.

## Consequences
- Fully deterministic demos and CI (`/spike` and `/clean`); the scripted mode shows autonomous switching.
- The 200–300 band means a value of 250 keeps whatever profile is active: no flapping.
- With a 5 s poll and N = 2, reaction time is ~10–15 s (CI uses `POLL_SECONDS=2`).
- **A real source plugs in behind the same `/status`** contract (`{"gco2_per_kwh": float}`): Electricity Maps `/v3/carbon-intensity/latest`, WattTime, or the UK Carbon Intensity API. Only `carbon-signal` changes.

## Sustainability note
Real grid intensity varies by 3–5× during a day in many regions. Thresholds should be set relative to the local grid mix (e.g. percentiles of the last week) rather than as fixed numbers.
