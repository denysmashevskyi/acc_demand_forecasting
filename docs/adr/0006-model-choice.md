# ADR 6: Model choice: seasonal naive (eco) vs Holt-Winters (full)

**Status:** accepted · **Date:** 2026-12-03

## Context
The course rule: no training or fine-tuning of large models; build from existing "lego bricks". Classical statistical forecasters fitted on the fly are fine. For carbon-aware switching we need two models with a **clear, measurable accuracy-vs-energy trade-off** behind one interface.

## Decision
One interface, `fit_predict(series, horizon) -> list[float]`:
- **eco = seasonal naive:** "same weekday last week". No fitting, microseconds of compute.
- **full = Holt-Winters** (statsmodels `ExponentialSmoothing`, additive trend + weekly seasonality), **fitted on every request** on the last 365 days. That's ~0.1 s of CPU per request, clearly heavier.
- Accuracy is measured at startup by a **backtest** (last 14 days held out, mean MAPE over 10 SKUs) and exported as `greencast_model_mape`.
- Data: deterministic synthetic daily demand (10 SKUs × 2 years; trend + weekly pattern + noise, seeded), validated at startup (no NaN, non-negative, expected length).

## Measured (Minikube, 5 req/s, 2-minute windows, Prometheus)

| Per request | full (Holt-Winters) | eco (seasonal naive) | eco vs full |
|---|---|---|---|
| Energy E (CodeCarbon, kWh) | 8.4 · 10⁻⁷ | 1.6 · 10⁻⁸ | **~50× less** |
| gCO₂e at 150 g/kWh (clean grid) | 1.3 · 10⁻⁴ | 2.4 · 10⁻⁶ | |
| gCO₂e at 350 g/kWh (dirty grid) | 2.9 · 10⁻⁴ (computed) | 5.6 · 10⁻⁶ (measured) | **−98 %** |
| SCI incl. embodied M = 3 · 10⁻⁵ g | ~1.5 · 10⁻⁴ (clean) | ~3.6 · 10⁻⁵ (dirty) | |
| Mean / p95 latency | 97 ms / 176 ms | 3.6 ms / 6.4 ms | |
| Backtest MAPE | **3.54 %** | 5.40 % | +1.9 points of error |

## Consequences
- The trade-off is real and visible: in dirty hours we accept ~1.9 percentage points more forecast error to cut operational emissions per request by ~98 %. Both profiles meet the latency SLO.
- For eco, embodied carbon M (a constant proxy) dominates SCI; reducing it would need fewer or longer-lived servers, not a lighter model.
- Holt-Winters could be cached (fit once per SKU per day) to make full cheap too. We deliberately refit per request to keep a heavy/light contrast for the demo; a production system would cache and use the profile switch for a genuinely expensive model (e.g. a large ML model).
- Energy numbers are CodeCarbon TDP-based estimates inside containers (ADR 3): the ratio is meaningful, the absolute values are approximate.

## Sustainability note
"Right-size the model to the grid": the cheapest gram of CO₂ is the computation we don't do when the grid is dirty, provided the accuracy loss is acceptable for the use case. For demand planning, a 1.9-point MAPE increase for some hours is usually acceptable; for a safety-critical forecast it might not be, and the thresholds would change.
