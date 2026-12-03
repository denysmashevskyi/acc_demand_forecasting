# ADR 3: Energy and carbon per request with CodeCarbon task tracking (SCI)

**Status:** accepted · **Date:** 2026-12-03

## Context
We must report the carbon footprint of the AI workload, preferably **per request** with location-based intensity (session 8), and show the difference between profiles.

## Decision
- One CodeCarbon 3.2.0 `EmissionsTracker(tracking_mode="process", measure_power_secs=1, save_to_file=False)` per pod, started at startup and stopped on shutdown (SIGTERM → FastAPI lifespan).
- Each request: `start_task()` → model → `stop_task()`; **E = `energy_consumed` (kWh)**. Only one task can be active, so a `threading.Lock` serialises measurement (endpoints are sync and run in FastAPI's thread pool). The overhead is ~1–2 ms.
- **I** = live intensity from carbon-signal (cached 3 s). **gCO₂e = E × I** (kWh × g/kWh = g). CodeCarbon's own `emissions` value (country average) is ignored.
- **SCI = (E·I + M) / R**, R = one forecast request, M = embodied proxy:
  a server with ~1200 kgCO₂e embodied, a 4-year life and 32 cores, ~0.1 s on one core per request →
  1.2·10⁶ g / 1.26·10⁸ s / 32 × 0.1 s ≈ **3·10⁻⁵ g per request** (constant).
- Exported live on `/metrics` (`greencast_energy_kwh_total`, `greencast_co2e_grams_total`, `greencast_sci_gco2e_per_request`), so **no Pushgateway** is needed. Exercise 10 pushed only on pod eviction; we want live per-request data.
- The meter sits behind a tiny interface (`measure(fn) -> (result, kWh)`), so unit tests use a `FakeMeter`.

## Consequences / limits
- **Inside containers there is no RAPL access**, so CodeCarbon falls back to a **constant CPU power estimate from TDP**. Energy ≈ power × duration, i.e. proportional to compute time. It ranks full vs eco correctly, but the absolute values are estimates.
- Serialising the measurement limits concurrency per pod. That is fine at ~5 rps; at higher load we would measure CPU time per request × assumed watts, and keep CodeCarbon's cumulative tracker as a cross-check (fallback plan).
- M is a rough constant and identical for both profiles; it matters only relative to E·I.
- A "dirty-grid eco request" can still emit more than a "clean-grid full request": the dashboard shows both E and E·I.

## Sustainability note
Measuring per request makes the carbon cost a first-class metric next to latency and accuracy, which is what lets the trade-off be decided (ADR 6).
