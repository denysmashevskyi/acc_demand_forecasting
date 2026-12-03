"""End-to-end test: the carbon-driven switch works in both directions with zero downtime.

Runs against a live cluster (Minikube locally, kind in CI), through port-forwards:
    python tests/e2e/switch_test.py --api http://localhost:8080 --signal http://localhost:8000 \
        --loadgen http://localhost:8001

Steps
  1. /clean, then: full serves, and GET /forecast through the API returns a forecast with profile=full
  2. /spike  -> within --timeout: eco has 1 ready replica, full has 0, the Service routes to eco,
               and the batch-forecast CronJob is suspended (shiftable workload)
  3. /clean  -> the reverse (CronJob resumed)
  4. the loadgen error counter did not increase (no failed requests during both switches)

"Which profile does the Service route to" is asked through carbon-signal's /serving endpoint: carbon-signal
calls http://forecaster:8000/where from INSIDE the cluster. Its pod is never removed, so its port-forward
stays up, while a port-forward to the forecaster itself is tied to one pod and breaks when that pod goes away.
"""

import argparse
import os
import subprocess
import sys
import time

import requests


def ready_replicas(deployment: str) -> int:
    out = subprocess.run(
        ["kubectl", "get", "deployment", deployment, "-o", "jsonpath={.status.readyReplicas}"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    return int(out or 0)  # empty when no replica is ready


def cronjob_suspended(name: str = "batch-forecast") -> bool:
    out = subprocess.run(
        ["kubectl", "get", "cronjob", name, "-o", "jsonpath={.spec.suspend}"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    return out == "true"


def served_profile(signal_url: str):
    """Profile that the forecaster Service routes to right now (asked from inside the cluster)."""
    try:
        return requests.get(f"{signal_url}/serving", timeout=3).json()["profile"]
    except Exception:
        return None


def api_forecast(api: str):
    try:
        return requests.get(f"{api}/forecast", params={"sku": "SKU-01"}, timeout=3).json()
    except Exception:
        return None  # port-forward (re)starting: try again


def loadgen_counter(loadgen: str, name: str) -> float:
    for _ in range(30):
        try:
            text = requests.get(f"{loadgen}/metrics", timeout=3).text
            for line in text.splitlines():
                if line.startswith(name + " "):
                    return float(line.split()[1])
        except requests.RequestException:
            pass
        time.sleep(2)
    raise RuntimeError(f"could not read {name} from {loadgen}/metrics")


def fail(message: str):
    """Print the failure and stop. In GitHub Actions also emit it as an annotation (visible on the run page)."""
    print(f"  FAIL {message}")
    if os.getenv("GITHUB_ACTIONS"):
        print(f"::error title=e2e switch test::{message}")
    sys.exit(1)


def wait_until(description: str, check, timeout: float, state=None) -> float:
    """Poll check() every 2 s. `state()` describes what we see; printed every ~10 s and on failure."""
    start = time.monotonic()
    polls = 0
    while time.monotonic() - start < timeout:
        if check():
            took = time.monotonic() - start
            print(f"  OK   {description} (after {took:.0f} s)")
            return took
        polls += 1
        if state and polls % 5 == 0:
            print(f"  ...  waiting: {state()}")
        time.sleep(2)
    fail(f"{description} (not within {timeout:.0f} s)" + (f"; last state: {state()}" if state else ""))


def signal(base: str, action: str):
    for _ in range(15):
        try:
            print(f"  ->   GET /{action}: {requests.get(f'{base}/{action}', timeout=3).json()}")
            return
        except requests.RequestException:
            time.sleep(2)
    fail(f"could not call /{action} on {base}")


def expect_profile(args, active: str, idle: str):
    def state():
        return (f"ready full={ready_replicas('forecaster-full')} eco={ready_replicas('forecaster-eco')}, "
                f"Service routes to {served_profile(args.signal)}")

    wait_until(
        f"forecaster-{active} ready=1, forecaster-{idle} ready=0, Service routes to profile={active}",
        lambda: ready_replicas(f"forecaster-{active}") == 1
        and ready_replicas(f"forecaster-{idle}") == 0
        and served_profile(args.signal) == active,
        args.timeout,
        state,
    )
    wait_until(
        f"batch-forecast CronJob {'suspended' if active == 'eco' else 'running'} (shiftable workload)",
        lambda: cronjob_suspended() == (active == "eco"),
        30,
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--api", default="http://localhost:8080")
    p.add_argument("--signal", default="http://localhost:8000")
    p.add_argument("--loadgen", default="http://localhost:8001")
    p.add_argument("--timeout", type=float, default=90)
    args = p.parse_args()

    print("1. start from a clean grid -> full")
    signal(args.signal, "clean")
    expect_profile(args, "full", "eco")
    wait_until("GET /forecast returns a forecast from profile=full",
               lambda: (api_forecast(args.api) or {}).get("profile") == "full", 60)
    errors_before = loadgen_counter(args.loadgen, "greencast_loadgen_errors_total")
    requests_before = loadgen_counter(args.loadgen, "greencast_loadgen_requests_total")

    print("2. carbon spike -> eco")
    signal(args.signal, "spike")
    expect_profile(args, "eco", "full")

    print("3. clean grid again -> full")
    signal(args.signal, "clean")
    expect_profile(args, "full", "eco")

    print("4. zero downtime: loadgen errors unchanged")
    time.sleep(6)  # let loadgen finish requests that were in flight during the last switch
    errors_after = loadgen_counter(args.loadgen, "greencast_loadgen_errors_total")
    requests_after = loadgen_counter(args.loadgen, "greencast_loadgen_requests_total")
    sent = requests_after - requests_before
    print(f"       loadgen sent {sent:.0f} requests during the test, errors {errors_before:.0f} -> {errors_after:.0f}")
    if sent <= 0:
        fail("loadgen sent no requests")
    if errors_after != errors_before:
        fail(f"{errors_after - errors_before:.0f} requests failed during the switches")
    print("  OK   no failed requests")
    print("E2E PASSED: switch full->eco->full works with zero downtime")


if __name__ == "__main__":
    main()
