from fastapi.testclient import TestClient

from carbon_signal.app import app


def test_status_shape():
    with TestClient(app) as c:
        body = c.get("/status").json()
        assert set(body) == {"gco2_per_kwh", "mode"}


def test_spike_updates_status_immediately():
    with TestClient(app) as c:
        c.get("/spike")
        assert c.get("/status").json() == {"gco2_per_kwh": 450, "mode": "manual"}
        c.get("/clean")
        assert c.get("/status").json() == {"gco2_per_kwh": 100, "mode": "manual"}
        c.get("/auto")
        assert c.get("/status").json()["mode"] == "scripted"


def test_set_validates_value():
    with TestClient(app) as c:
        assert c.get("/set", params={"value": -5}).status_code == 422
        assert c.get("/set", params={"value": 320}).json()["gco2_per_kwh"] == 320


def test_history_and_dashboard_and_metrics():
    with TestClient(app) as c:
        c.get("/spike")
        assert isinstance(c.get("/history", params={"n": 5}).json(), list)
        assert "Carbon intensity" in c.get("/").text
        assert "greencast_grid_intensity_gco2_per_kwh" in c.get("/metrics/").text


def test_serving_reports_unreachable_forecaster():
    with TestClient(app) as c:
        body = c.get("/serving").json()
        assert body["profile"] is None  # no forecaster running in unit tests
