"""Forecaster REST API.

One image, two profiles picked by env MODEL_PROFILE:
  full -> Holt-Winters (accurate, heavier)     eco -> seasonal naive (cheap)

Run in the container with:  uvicorn forecaster.app:build --factory --host 0.0.0.0 --port 8000
"""

import os
import socket
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query
from prometheus_client import make_asgi_app

from forecaster import metrics
from forecaster.carbon import CodeCarbonMeter, IntensityCache, RollingAverage, gco2e, sci_per_request
from forecaster.data import generate_demand, validate
from forecaster.models import backtest, get_model


def create_app(profile: str, meter, intensity, data=None) -> FastAPI:
    """Build the app. `meter` measures energy, `intensity.get()` returns gCO2/kWh (injected so tests can fake them)."""
    model = get_model(profile)
    data = data if data is not None else generate_demand()
    validate(data)
    pod = socket.gethostname()
    node = os.getenv("NODE_NAME", "unknown")  # set by the Kubernetes downward API
    sci_avg = RollingAverage(size=50)

    # Accuracy of this profile's model, measured once at startup on a holdout window.
    metrics.MAPE.labels(profile).set(backtest(model, data))
    metrics.BUILD.info({"profile": profile, "model": model.name})
    # Create the counter series at 0 right away, so Prometheus increase() also counts the first request.
    metrics.REQUESTS.labels(profile, model.name)
    metrics.ENERGY.labels(profile)
    metrics.CO2E.labels(profile)

    @asynccontextmanager
    async def lifespan(app):
        yield
        meter.stop()  # on shutdown (SIGTERM from Kubernetes) stop the CodeCarbon tracker

    app = FastAPI(title="GreenCast forecaster", lifespan=lifespan)

    # Plain `def` (not async): FastAPI runs it in a thread pool; the meter's lock serialises measurement.
    @app.get("/forecast")
    def forecast(sku: str, horizon: int = Query(1, ge=1, le=30)):
        if sku not in data:
            raise HTTPException(status_code=404, detail=f"unknown sku {sku}")
        start = time.perf_counter()
        values, energy_kwh = meter.measure(lambda: model.fit_predict(data[sku], horizon))
        current_intensity = intensity.get()
        grams = gco2e(energy_kwh, current_intensity)

        metrics.REQUESTS.labels(profile, model.name).inc()
        metrics.ENERGY.labels(profile).inc(energy_kwh)
        metrics.CO2E.labels(profile).inc(grams)
        metrics.SCI.labels(profile).set(sci_avg.add(sci_per_request(energy_kwh, current_intensity)))
        metrics.LATENCY.labels(profile).observe(time.perf_counter() - start)

        return {
            "sku": sku,
            "horizon": horizon,
            "forecast": [round(v, 2) for v in values],
            "model": model.name,
            "profile": profile,
            "energy_kwh": energy_kwh,
            "gco2e": grams,
            "intensity": current_intensity,
            "pod": pod,
        }

    @app.get("/where")
    def where():
        # Which profile/pod/node serves right now (the carbon-signal dashboard shows this).
        return {"profile": profile, "model": model.name, "pod": pod, "node": node}

    @app.get("/healthz")
    def healthz():
        return {"status": "ok"}

    app.mount("/metrics", make_asgi_app())
    return app


def build() -> FastAPI:
    """Factory used by uvicorn in the container: real CodeCarbon meter + live intensity."""
    profile = os.getenv("MODEL_PROFILE", "full")
    signal_url = os.getenv("CARBON_SIGNAL_URL", "http://carbon-signal:8000/status")
    return create_app(profile, meter=CodeCarbonMeter(profile), intensity=IntensityCache(signal_url))
