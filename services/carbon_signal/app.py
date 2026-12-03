"""carbon-signal: publishes a simulated grid carbon intensity. Adapted from the course exercise 10 price simulator.

Endpoints
  /status            current {"gco2_per_kwh", "mode"}  (the controller and the forecaster read this)
  /history?n=        last n samples, for the dashboard chart
  /                  HTML dashboard
  /spike /clean      manual 450 / 100 g/kWh   (GET, so they work from a browser and Invoke-RestMethod)
  /set?value=        manual value
  /auto              back to the scripted "day"
  /serving           which forecaster profile/pod is serving right now (asks the forecaster Service)
  /config            controller thresholds, so the dashboard can draw them
  /metrics           Prometheus
"""

import asyncio
import os
import random
import time
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path

import requests
from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse
from prometheus_client import Gauge, make_asgi_app

from carbon_signal.profile import Signal

PHASE_SECONDS = float(os.getenv("PHASE_SECONDS", "180"))
FORECASTER_WHERE_URL = os.getenv("FORECASTER_WHERE_URL", "http://forecaster:8000/where")
HIGH_THRESHOLD = float(os.getenv("HIGH_THRESHOLD", "300"))
LOW_THRESHOLD = float(os.getenv("LOW_THRESHOLD", "200"))
TICK_SECONDS = 2
HISTORY_SIZE = 300  # one sample every 2 s -> last 10 minutes

g_intensity = Gauge("greencast_grid_intensity_gco2_per_kwh", "Simulated grid carbon intensity (gCO2/kWh)")
signal = Signal(phase_s=PHASE_SECONDS)
history = deque(maxlen=HISTORY_SIZE)


def _status():
    return {"gco2_per_kwh": signal.value, "mode": signal.mode}


def _record():
    """Publish the current value: gauge for Prometheus + one point in the history."""
    g_intensity.set(signal.value)
    history.append({"t": round(time.time(), 1), "gco2": signal.value, "mode": signal.mode})


async def simulator_loop():
    start = time.time()
    while True:
        signal.tick(time.time() - start, noise=random.uniform(-10, 10))
        _record()
        await asyncio.sleep(TICK_SECONDS)


@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(simulator_loop())  # background loop, like the exercise's startup task
    yield
    task.cancel()


app = FastAPI(title="GreenCast carbon-signal", lifespan=lifespan)


@app.get("/status")
def status():
    return _status()


@app.get("/history")
def get_history(n: int = HISTORY_SIZE):
    return list(history)[-n:]


@app.get("/", response_class=HTMLResponse)
def dashboard():
    return (Path(__file__).parent / "dashboard.html").read_text(encoding="utf-8")


@app.get("/spike")
def spike():
    signal.spike()
    _record()  # publish immediately, don't wait for the next tick
    return _status()


@app.get("/clean")
def clean():
    signal.clean()
    _record()
    return _status()


@app.get("/set")
def set_value(value: float = Query(..., ge=0)):
    signal.set(value)
    _record()
    return _status()


@app.get("/auto")
def auto():
    signal.auto()
    return _status()


@app.get("/config")
def config():
    return {"high": HIGH_THRESHOLD, "low": LOW_THRESHOLD, "phase_seconds": PHASE_SECONDS}


@app.get("/serving")
def serving():
    # Goes through the forecaster Service, so it shows whichever profile Kubernetes routes to right now.
    try:
        return requests.get(FORECASTER_WHERE_URL, timeout=1).json()
    except Exception:
        return {"profile": None, "model": None, "pod": None, "node": None}


app.mount("/metrics", make_asgi_app())
