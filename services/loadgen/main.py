"""loadgen: a steady stream of forecast requests (~RPS per second, random SKUs).

It counts every request and every failure. Because it runs inside the cluster and goes through the
forecaster Service, its error counter is our proof that profile switches cause no downtime.
"""

import logging
import os
import random
import time

import requests
from prometheus_client import Counter, start_http_server

TARGET_URL = os.getenv("TARGET_URL", "http://forecaster:8000/forecast")
RPS = float(os.getenv("RPS", "5"))
SKUS = [f"SKU-{i:02d}" for i in range(1, 11)]

REQUESTS = Counter("greencast_loadgen_requests_total", "Requests sent by the load generator")
ERRORS = Counter("greencast_loadgen_errors_total", "Failed requests (non-200 or no answer within 2 s)")

log = logging.getLogger("loadgen")


def send_one() -> bool:
    REQUESTS.inc()
    try:
        status = requests.get(TARGET_URL, params={"sku": random.choice(SKUS)}, timeout=2).status_code
        ok, reason = status == 200, f"HTTP {status}"
    except requests.RequestException as e:
        ok, reason = False, f"{type(e).__name__}: {str(e)[:150]}"
    if not ok:
        ERRORS.inc()
        log.warning("request failed: %s", reason)  # the reason tells us HOW a switch broke a request
    return ok


def wait_for_target():
    """Don't count anything until the forecaster has answered once: startup is not a 'switch'."""
    while True:
        try:
            if requests.get(TARGET_URL, params={"sku": SKUS[0]}, timeout=2).status_code == 200:
                return
        except requests.RequestException:
            pass
        log.info("waiting for %s ...", TARGET_URL)
        time.sleep(2)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    start_http_server(8000)  # /metrics for Prometheus (and for the e2e test)
    wait_for_target()
    log.info("sending %.1f req/s to %s", RPS, TARGET_URL)
    while True:
        started = time.monotonic()
        send_one()
        time.sleep(max(0.0, 1 / RPS - (time.monotonic() - started)))


if __name__ == "__main__":
    main()
