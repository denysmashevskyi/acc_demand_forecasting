# GreenCast: carbon-aware demand forecasting on Kubernetes

[![CI/CD](../../actions/workflows/ci-cd.yml/badge.svg)](../../actions/workflows/ci-cd.yml)

GreenCast is a small REST API that forecasts next-day demand for 10 products (SKUs).
It **adapts to the carbon intensity of the electricity grid**:

- **Clean grid:** the API serves the accurate but heavier **Holt-Winters** model (`full` profile).
- **Dirty grid** (intensity above a threshold): a controller switches Kubernetes over to the cheap **seasonal-naive** model (`eco` profile), with no downtime.
- **Clean again:** it switches back.

Every request's energy is measured with **CodeCarbon** and turned into **gCO₂e per request (SCI)**.
Prometheus and Grafana show it all, and **GitHub Actions** proves the switch end to end on a fresh Kubernetes cluster for every push.

> Course project for *AI Architecture & Cloud Computing* (IMC Krems). Video: https://www.youtube.com/watch?v=ss6DEzSMY9Y.

## Architecture

```
            ┌──────────────┐   GET /status       ┌──────────────────┐
            │ carbon-signal│◄────────────────────│ carbon-controller│── scales Deployments (RBAC) ─┐
            │ (+dashboard) │                      │ (Python loop)    │                              │
            └──────┬───────┘                      └────────┬─────────┘                              ▼
                   │ /metrics                              │ /metrics          ┌──────────────────────────┐
                   ▼                                       ▼                   │ Service "forecaster"     │
            ┌─────────────┐  scrape (pod annotations)                          │  ├ forecaster-full (HW)  │
            │ Prometheus  │◄──────────────────────────── /metrics ─────────────│  └ forecaster-eco (naive)│
            └──────┬──────┘                                                    └────────────▲─────────────┘
                   ▼                                                                        │ GET /forecast
            ┌─────────────┐ datasource + dashboard provisioned from this repo       ┌───────┴──────┐
            │ Grafana     │                                                         │ loadgen 5 rps│
            └─────────────┘                                                         └──────────────┘
```

| Component | What it does | Code |
|---|---|---|
| **forecaster** | `GET /forecast?sku=SKU-01&horizon=1`. One image with two profiles (`MODEL_PROFILE=full\|eco`), deployed as two Deployments behind one Service. Measures energy per request with CodeCarbon and computes gCO₂e. | [services/forecaster](services/forecaster) |
| **carbon-signal** | A *simulated* grid carbon intensity: a scripted "day" of 3-minute clean (~100 g/kWh) and dirty (~450 g/kWh) phases, plus manual **Spike / Clean / Auto** buttons on a dashboard. | [services/carbon_signal](services/carbon_signal) |
| **carbon-controller** | Every 5 s: reads the intensity and applies `decide()` with hysteresis. Only when the decision changes does it switch, make-before-break: scale the target to 1, wait until Ready, then scale the other to 0. | [services/controller](services/controller) |
| **loadgen** | Sends ~5 requests/s through the Service and counts failures. This is the proof that switches cause zero downtime. | [services/loadgen](services/loadgen) |
| **Prometheus + Grafana** | Pod-annotation discovery every 5 s; the dashboard and datasource are provisioned from the repo (no clicking). | [deploy/k8s](deploy/k8s) |
| **batch-forecast** | A *shiftable* CronJob (forecast of all SKUs every 2 min). The controller suspends it while the grid is dirty. | [services/loadgen/batch.py](services/loadgen/batch.py) |

Design decisions: [ADRs](docs/adr). Diagrams: [C4 containers](docs/uml/containers.svg), [classes](docs/uml/class.svg), [sequence: forecast request](docs/uml/sequence-forecast.svg), [sequence: carbon-driven switch](docs/uml/sequence-switch.svg).

## Run it on Windows (Minikube)

**Prerequisites:** Docker Desktop, Minikube (docker driver, containerd runtime), kubectl, Python 3.11, Git.
All commands are **PowerShell**, run from the repo root.

```powershell
# once, if PowerShell refuses to run scripts:
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned

minikube start                      # first time: minikube start --driver=docker --cpus=4 --memory=6g
.\tasks.ps1 setup                   # creates .venv and installs dev dependencies
.\tasks.ps1 test                    # ruff + pytest   -> "... passed"
.\tasks.ps1 build                   # builds the 4 images inside Minikube (takes a few minutes the first time)
.\tasks.ps1 deploy                  # kubectl apply -k deploy/k8s + waits until everything is rolled out
.\tasks.ps1 forward                 # port-forwards in the background of this window
```

Then open:

| URL | What |
|---|---|
| http://localhost:8000/ | carbon-signal dashboard: intensity, what's serving now, **Spike / Clean / Auto** buttons |
| http://localhost:3000/ | Grafana: the GreenCast dashboard opens as the home page (admin/admin to edit) |
| http://localhost:8080/forecast?sku=SKU-01 | the forecast API |
| http://localhost:9090/ | Prometheus |

```powershell
Invoke-RestMethod "http://localhost:8080/forecast?sku=SKU-01&horizon=3"
# sku : SKU-01   horizon : 3   forecast : {..}   model : holt_winters   profile : full
# energy_kwh : 2E-06   gco2e : 0.0002   intensity : 100.0   pod : forecaster-full-...

.\tasks.ps1 spike     # grid gets dirty -> within ~10-25 s the controller switches to eco
.\tasks.ps1 logs      # 21:03:15 intensity=450 -> switching full→eco
.\tasks.ps1 clean     # -> back to full
.\tasks.ps1 auto      # back to the scripted day (switches every 3 minutes by itself)
.\tasks.ps1 e2e       # automated proof: full -> eco -> full, 0 failed requests
.\tasks.ps1 status    # kubectl get deploy,pods,cronjob
```

Other tasks: `stop-forward`, `teardown`. Why port-forward? With the docker driver on Windows, NodePorts on `minikube ip` can't be reached from the browser.
A port-forward to a Service sticks to one pod and dies when a switch removes that pod, so `tasks.ps1 forward` restarts each forward in a loop.

## Service Level Objectives

| SLO | Target | Where to see it |
|---|---|---|
| Latency | p95 of `/forecast` < **500 ms** | Grafana "p95 latency vs SLO" (red line at 0.5 s) |
| Availability | error rate < **1 %**, also during profile switches | Grafana "Error rate vs SLO", "Loadgen failed requests"; asserted by the e2e test (0 failures) |

## How carbon is measured (and the limits)

- **Energy E per request:** one CodeCarbon 3.2.0 `EmissionsTracker` per pod (`tracking_mode="process"`) and one *task* per request (`start_task` / `stop_task`, giving `energy_consumed` in kWh). CodeCarbon allows only one active task, so measurement is serialised with a lock (fine at ~5 rps).
- **Intensity I:** from carbon-signal (live, cached 3 s). This is *location-based* intensity. We ignore CodeCarbon's own `emissions` value, which uses a country average.
- **gCO₂e per request = E × I**, and **SCI = (E·I + M) / R** with R = 1 request and **M** = an embodied-carbon share per request (constant proxy of 3·10⁻⁵ g, derivation in [ADR 3](docs/adr/0003-energy-measurement.md)).
- **Limitation:** inside containers there is no access to RAPL energy counters, so CodeCarbon *estimates* CPU power from the CPU's TDP (constant power × time). Energy is therefore roughly proportional to compute time. This still ranks the profiles correctly (Holt-Winters costs more than seasonal naive), but the absolute numbers are estimates, not measurements.
- The grid signal is **simulated**, as the course asks. A real source (Electricity Maps, WattTime, UK Carbon Intensity API) would plug in behind the same `/status` endpoint.

## Trade-off: accuracy vs carbon (measured)

Measured on Minikube at 5 req/s over 2-minute windows (Prometheus queries; details in [ADR 6](docs/adr/0006-model-choice.md)):

| Per request | full (Holt-Winters) | eco (seasonal naive) |
|---|---|---|
| Energy (CodeCarbon) | 8.4 · 10⁻⁷ kWh | 1.6 · 10⁻⁸ kWh (**~50× less**) |
| gCO₂e on a dirty grid (350 g/kWh) | 2.9 · 10⁻⁴ g | 5.6 · 10⁻⁶ g (**−98 %**) |
| Mean / p95 latency | 97 / 176 ms | 3.6 / 6.4 ms |
| Forecast error (backtest MAPE) | **3.54 %** | 5.40 % |

On a dirty grid we accept ~1.9 points more forecast error to cut operational emissions per request by ~98 %. The **shiftable** batch job (`batch-forecast` CronJob, every 2 min) is suspended while the grid is dirty and resumes when it is clean.

## CI/CD

[`.github/workflows/ci-cd.yml`](.github/workflows/ci-cd.yml), on GitHub-hosted `ubuntu-latest` runners:

1. **test:** `ruff check` + `pytest` (models, data validation, carbon/SCI maths, `decide()`, signal profile, API contracts with a fake energy meter).
2. **e2e-kind** (push to `main`): creates a Kubernetes cluster with **kind**, builds the 4 images tagged with the commit SHA, deploys everything, and runs [`tests/e2e/switch_test.py`](tests/e2e/switch_test.py): spike → eco is active and full scaled to 0; clean → back to full; the loadgen error counter didn't change.

So every push to `main` is deployed to a fresh cluster and verified end to end. The local Minikube is updated with `.\tasks.ps1 build; .\tasks.ps1 deploy`. Why there's no self-hosted runner: see ADR 4.

## Repository layout

```
services/      forecaster, carbon_signal, controller, loadgen (each: code + Dockerfile + requirements.txt)
deploy/k8s/    Kubernetes manifests (kubectl apply -k), Prometheus, Grafana, dashboards/greencast.json
tests/         unit tests; e2e/switch_test.py (used by CI and .\tasks.ps1 e2e)
docs/          adr/ (decisions), uml/ (diagrams)
tasks.ps1      task runner for Windows PowerShell
```
