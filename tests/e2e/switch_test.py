"""End-to-end test: the carbon-driven switch works in both directions with zero downtime.

Runs against a live cluster (Minikube locally, kind in CI), through port-forwards:
    python tests/e2e/switch_test.py --api http://localhost:8080 --signal http://localhost:8000 \
        --loadgen http://localhost:8001

Steps
  1. /clean, then wait until the API answers with profile=full
  2. /spike  -> within --timeout: eco has 1 ready replica, full has 0, /forecast says profile=eco,
               and the batch-forecast CronJob is suspended (shiftable workload)
  3. /clean  -> the reverse (CronJob resumed)
  4. the loadgen error counter did not increase (no failed requests during both switches)

Note: a port-forward to a Service sticks to ONE pod and dies when that pod is removed, so the
forwarders are run in a restart loop (tasks.ps1 forward / the CI workflow). This script simply retries.
"""

import argparse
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


def api_profile(api: str):
    try:
        return requests.get(f"{api}/forecast", params={"sku": "SKU-01"}, timeout=3).json()["profile"]
    except Exception:
        return None  # port-forward restarting or pod switching: try again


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


def wait_until(description: str, check, timeout: float) -> float:
    start = time.monotonic()
    while time.monotonic() - start < timeout:
        if check():
            took = time.monotonic() - start
            print(f"  OK   {description} (after {took:.0f} s)")
            return took
        time.sleep(2)
    print(f"  FAIL {description} (not within {timeout:.0f} s)")
    sys.exit(1)


def signal(base: str, action: str):
    for _ in range(15):
        try:
            print(f"  ->   GET /{action}: {requests.get(f'{base}/{action}', timeout=3).json()}")
            return
        except requests.RequestException:
            time.sleep(2)
    print(f"  FAIL could not call /{action} on {base}")
    sys.exit(1)


def expect_profile(args, active: str, idle: str):
    wait_until(
        f"forecaster-{active} ready=1, forecaster-{idle} ready=0, /forecast says profile={active}",
        lambda: ready_replicas(f"forecaster-{active}") == 1
        and ready_replicas(f"forecaster-{idle}") == 0
        and api_profile(args.api) == active,
        args.timeout,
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
        print("  FAIL loadgen sent no requests")
        sys.exit(1)
    if errors_after != errors_before:
        print("  FAIL requests failed during a switch")
        sys.exit(1)
    print("  OK   no failed requests")
    print("E2E PASSED: switch full->eco->full works with zero downtime")


if __name__ == "__main__":
    main()
