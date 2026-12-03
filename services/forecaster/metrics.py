"""Prometheus metrics of the forecaster (scraped from /metrics; all prefixed greencast_)."""

from prometheus_client import Counter, Gauge, Histogram, Info

REQUESTS = Counter("greencast_requests_total", "Forecast requests served", ["profile", "model"])
LATENCY = Histogram(
    "greencast_request_latency_seconds",
    "Forecast request latency",
    ["profile"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.2, 0.3, 0.5, 0.75, 1.0, 2.5),
)
ENERGY = Counter("greencast_energy_kwh_total", "Energy used by forecast requests (kWh)", ["profile"])
CO2E = Counter("greencast_co2e_grams_total", "Operational emissions of forecast requests (gCO2e)", ["profile"])
SCI = Gauge("greencast_sci_gco2e_per_request", "SCI per request, rolling average (gCO2e)", ["profile"])
MAPE = Gauge("greencast_model_mape", "Backtest MAPE of the active model (percent)", ["profile"])
BUILD = Info("greencast_build", "Which profile/model this pod serves")  # exported as greencast_build_info
