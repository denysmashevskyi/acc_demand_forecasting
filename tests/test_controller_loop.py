from controller.decide import Thresholds
from controller.main import Controller, infer_profile, switch


class FakeCluster:
    """In-memory stand-in for the Kubernetes API. `never_ready` deployments never become Ready."""

    def __init__(self, full=1, eco=0, never_ready=()):
        self.replicas_by_name = {"forecaster-full": full, "forecaster-eco": eco}
        self.never_ready = set(never_ready)
        self.calls = []

    def replicas(self, name):
        return self.replicas_by_name[name]

    def ready_replicas(self, name):
        return 0 if name in self.never_ready else self.replicas_by_name[name]

    def scale(self, name, n):
        self.calls.append(("scale", name, n))
        self.replicas_by_name[name] = n


def no_sleep(_seconds):
    pass


def test_infer_profile_from_replicas():
    assert infer_profile(FakeCluster(full=1, eco=0)) == "full"
    assert infer_profile(FakeCluster(full=0, eco=1)) == "eco"
    assert infer_profile(FakeCluster(full=1, eco=1)) == "full"  # mid-switch: full still serves
    assert infer_profile(FakeCluster(full=0, eco=0)) == "full"


def test_switch_scales_up_target_before_scaling_down_other():
    cluster = FakeCluster(full=1, eco=0)
    assert switch(cluster, "eco", timeout_s=5, poll_s=1, sleep=no_sleep) is True
    assert cluster.calls == [("scale", "forecaster-eco", 1), ("scale", "forecaster-full", 0)]


def test_switch_timeout_keeps_old_profile():
    cluster = FakeCluster(full=1, eco=0, never_ready=["forecaster-eco"])
    assert switch(cluster, "eco", timeout_s=5, poll_s=1, sleep=no_sleep) is False
    assert cluster.replicas("forecaster-full") == 1  # old profile keeps serving
    assert ("scale", "forecaster-full", 0) not in cluster.calls


def make_controller(cluster, readings):
    values = iter(readings)

    def fetch():
        value = next(values)
        if isinstance(value, Exception):
            raise value
        return value

    return Controller(cluster, fetch, Thresholds(high=300, low=200, n=2), timeout_s=5, poll_s=1, sleep=no_sleep)


def test_controller_switches_both_ways_and_acts_only_on_change():
    cluster = FakeCluster(full=1, eco=0)
    ctl = make_controller(cluster, [450, 450, 450, 100, 100, 100])
    results = [ctl.step() for _ in range(6)]
    assert results == [None, "eco", None, None, "full", None]
    assert infer_profile(cluster) == "full"
    assert len(cluster.calls) == 4  # two scale calls per switch, nothing else


def test_controller_step_keeps_profile_when_signal_down():
    cluster = FakeCluster(full=0, eco=1)
    ctl = make_controller(cluster, [ConnectionError("signal down"), ConnectionError("signal down")])
    assert ctl.step() is None
    assert ctl.step() is None
    assert cluster.calls == []


def test_controller_restart_in_eco_does_not_switch_back():
    cluster = FakeCluster(full=0, eco=1)  # a previous controller left eco active
    ctl = make_controller(cluster, [450, 250])
    assert ctl.step() is None
    assert ctl.step() is None
    assert cluster.calls == []


def test_switch_counter_series_exist_from_start():
    """Prometheus increase() needs a 0 sample first, so both label values must exist before any switch."""
    from prometheus_client import REGISTRY

    make_controller(FakeCluster(), [])
    for to in ("eco", "full"):
        assert REGISTRY.get_sample_value("greencast_profile_switches_total", {"to": to}) is not None
