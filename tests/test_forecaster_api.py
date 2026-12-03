import pytest
from fastapi.testclient import TestClient

from forecaster.app import create_app
from forecaster.carbon import FakeMeter


class FixedIntensity:
    def get(self):
        return 400.0


@pytest.fixture(scope="module", params=["eco", "full"])
def client(request):
    app = create_app(request.param, meter=FakeMeter(kwh_per_call=1e-6), intensity=FixedIntensity())
    with TestClient(app) as c:
        c.profile = request.param
        yield c


def test_forecast_contract(client):
    r = client.get("/forecast", params={"sku": "SKU-01", "horizon": 3})
    assert r.status_code == 200
    body = r.json()
    assert set(body) >= {"sku", "horizon", "forecast", "model", "profile", "energy_kwh", "gco2e", "intensity", "pod"}
    assert body["sku"] == "SKU-01" and body["horizon"] == 3 and len(body["forecast"]) == 3
    assert body["profile"] == client.profile
    assert body["model"] == {"eco": "seasonal_naive", "full": "holt_winters"}[client.profile]
    assert body["energy_kwh"] == 1e-6
    assert body["intensity"] == 400.0
    assert body["gco2e"] == pytest.approx(1e-6 * 400.0)


def test_forecast_default_horizon_is_one(client):
    assert len(client.get("/forecast", params={"sku": "SKU-02"}).json()["forecast"]) == 1


def test_forecast_unknown_sku_404(client):
    assert client.get("/forecast", params={"sku": "SKU-99"}).status_code == 404


@pytest.mark.parametrize("horizon", [0, 31, -1])
def test_forecast_bad_horizon_422(client, horizon):
    assert client.get("/forecast", params={"sku": "SKU-01", "horizon": horizon}).status_code == 422


def test_where(client):
    body = client.get("/where").json()
    assert set(body) == {"profile", "model", "pod", "node"}
    assert body["profile"] == client.profile


def test_healthz(client):
    assert client.get("/healthz").json() == {"status": "ok"}


def test_metrics_exposed(client):
    client.get("/forecast", params={"sku": "SKU-01"})
    text = client.get("/metrics/").text
    for name in [
        "greencast_requests_total",
        "greencast_request_latency_seconds",
        "greencast_energy_kwh_total",
        "greencast_co2e_grams_total",
        "greencast_sci_gco2e_per_request",
        "greencast_model_mape",
        "greencast_build_info",
    ]:
        assert name in text
