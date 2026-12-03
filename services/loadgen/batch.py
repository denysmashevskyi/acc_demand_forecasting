"""batch-forecast: a one-shot job that forecasts the next 7 days for every SKU (e.g. for planning reports).

It runs as a Kubernetes CronJob. It is a *shiftable* workload: nobody needs the result at a precise
minute, so the carbon-controller suspends the CronJob while the grid is dirty and resumes it when it is clean.
"""

import os
import sys

import requests

from loadgen.main import SKUS

TARGET_URL = os.getenv("TARGET_URL", "http://forecaster:8000/forecast")


def main() -> int:
    failures = 0
    for sku in SKUS:
        try:
            r = requests.get(TARGET_URL, params={"sku": sku, "horizon": 7}, timeout=10)
            r.raise_for_status()
            body = r.json()
            print(f"{sku}: next 7 days {body['forecast']} ({body['model']}, {body['gco2e']:.6f} gCO2e)")
        except Exception as e:
            failures += 1
            print(f"{sku}: FAILED {e}")
    print(f"batch done: {len(SKUS) - failures}/{len(SKUS)} SKUs")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
