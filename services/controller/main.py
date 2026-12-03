"""carbon-controller: the control loop from course exercise 10 (energy_scheduler.sh), in Python.

Every POLL_SECONDS:
  1. read the carbon intensity from carbon-signal
  2. see which forecaster profile is active (from the Deployments' replica counts)
  3. decide() which profile should be active
  4. only if that differs: switch with no downtime (scale target up, wait until Ready, scale the other down)
  5. shiftable workload: keep the batch CronJob suspended while eco is active (dirty grid), running in full
"""

import logging
import os
import time
from collections import deque

import requests
from prometheus_client import Counter, Gauge, start_http_server

from controller.decide import Thresholds, decide

DEPLOYMENTS = {"full": "forecaster-full", "eco": "forecaster-eco"}
OTHER = {"full": "eco", "eco": "full"}

ACTIVE = Gauge("greencast_active_profile", "Active forecaster profile (0=full, 1=eco)")
SWITCHES = Counter("greencast_profile_switches_total", "Profile switches done by the controller", ["to"])
INTENSITY_SEEN = Gauge("greencast_controller_intensity_seen", "Last carbon intensity read by the controller")
BATCH_SUSPENDED = Gauge("greencast_batch_suspended", "Shiftable batch CronJob suspended (1) or running (0)")
for _profile in DEPLOYMENTS:
    SWITCHES.labels(_profile)  # create both series at 0, so Prometheus increase() also counts the first switch

log = logging.getLogger("controller")


def infer_profile(cluster) -> str:
    """eco only if eco runs and full is scaled to 0; anything else counts as full (full is the default)."""
    if cluster.replicas(DEPLOYMENTS["eco"]) > 0 and cluster.replicas(DEPLOYMENTS["full"]) == 0:
        return "eco"
    return "full"


def switch(cluster, target: str, timeout_s: float = 90, poll_s: float = 1, sleep=time.sleep) -> bool:
    """Make-before-break: start the target, wait until it is Ready, then stop the other profile.

    The Service selects both Deployments (label app=forecaster) and only sends traffic to Ready pods,
    so requests keep flowing during the whole switch. Returns False (and changes nothing else)
    if the target does not become Ready in time.
    """
    cluster.scale(DEPLOYMENTS[target], 1)
    for _ in range(int(timeout_s / poll_s)):
        if cluster.ready_replicas(DEPLOYMENTS[target]) >= 1:
            cluster.scale(DEPLOYMENTS[OTHER[target]], 0)
            return True
        sleep(poll_s)
    log.error("%s not Ready after %ss, keeping %s", DEPLOYMENTS[target], timeout_s, OTHER[target])
    return False


class Controller:
    def __init__(self, cluster, fetch_intensity, cfg: Thresholds, timeout_s=90, poll_s=1, sleep=time.sleep,
                 batch_cronjob: str | None = None):
        self.cluster = cluster
        self.fetch_intensity = fetch_intensity
        self.cfg = cfg
        self.recent = deque(maxlen=cfg.n)  # last N readings
        self.timeout_s, self.poll_s, self.sleep = timeout_s, poll_s, sleep
        self.batch_cronjob = batch_cronjob  # name of the shiftable CronJob, or None
        self.batch_suspended = None  # unknown until the first step

    def sync_batch(self, active: str):
        """Suspend the batch CronJob while eco is active (dirty grid); only call the API when that changes."""
        wanted = active == "eco"
        if self.batch_cronjob is None or wanted == self.batch_suspended:
            return
        self.cluster.set_cronjob_suspended(self.batch_cronjob, wanted)
        self.batch_suspended = wanted
        BATCH_SUSPENDED.set(1 if wanted else 0)
        log.info("batch CronJob %s %s", self.batch_cronjob, "suspended" if wanted else "resumed")

    def step(self) -> str | None:
        """One loop iteration. Returns the new profile if we switched, else None.

        Errors (signal or Kubernetes API unreachable) are logged and the loop just tries again next time,
        so one failed call never crashes the controller.
        """
        try:
            return self._step()
        except Exception as e:
            log.warning("step failed (%s), keeping current profile", e)
            return None

    def _step(self) -> str | None:
        intensity = self.fetch_intensity()
        self.recent.append(intensity)
        INTENSITY_SEEN.set(intensity)

        current = infer_profile(self.cluster)  # re-read every time, so restarts and re-deploys are safe
        target = decide(current, list(self.recent), self.cfg)
        ACTIVE.set(1 if current == "eco" else 0)
        self.sync_batch(current)
        if target == current:
            return None  # act only when the decision changes

        log.info("intensity=%.0f -> switching %s→%s", intensity, current, target)
        if not switch(self.cluster, target, self.timeout_s, self.poll_s, self.sleep):
            return None
        SWITCHES.labels(target).inc()
        ACTIVE.set(1 if target == "eco" else 0)
        self.sync_batch(target)
        log.info("now serving %s", target)
        return target


def main():
    from controller.k8s import Cluster  # imported here so unit tests don't need a cluster

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    signal_url = os.getenv("CARBON_SIGNAL_URL", "http://carbon-signal:8000/status")
    poll_seconds = float(os.getenv("POLL_SECONDS", "5"))
    cfg = Thresholds(
        high=float(os.getenv("HIGH_THRESHOLD", "300")),
        low=float(os.getenv("LOW_THRESHOLD", "200")),
        n=int(os.getenv("CONSECUTIVE_READINGS", "2")),
    )

    def fetch_intensity():
        return float(requests.get(signal_url, timeout=2).json()["gco2_per_kwh"])

    start_http_server(8000)  # /metrics for Prometheus
    batch_cronjob = os.getenv("BATCH_CRONJOB") or None  # e.g. "batch-forecast"
    controller = Controller(Cluster(os.getenv("NAMESPACE", "default")), fetch_intensity, cfg,
                            batch_cronjob=batch_cronjob)
    log.info("started: high=%s low=%s n=%s poll=%ss, active=%s",
             cfg.high, cfg.low, cfg.n, poll_seconds, infer_profile(controller.cluster))
    while True:
        controller.step()
        time.sleep(poll_seconds)


if __name__ == "__main__":
    main()
