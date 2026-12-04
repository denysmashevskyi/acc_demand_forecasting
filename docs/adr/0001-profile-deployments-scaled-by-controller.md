# ADR 1: Two profile Deployments, scaled by a carbon controller

**Status:** accepted · **Date:** 2026-12-03

## Context
The forecast API must adapt to grid carbon intensity: when the grid is dirty it should spend less energy per request, but it must keep serving (SLO: < 1 % errors, also during changes). We run on a single-node Minikube laptop cluster and in CI on kind.

Options considered:
1. **In-process model swap**: each request asks the signal and picks a model (course exercise 10 "strategy 1", `select_model()`).
2. **Taint-based node migration**: taint nodes so the pod is evicted and rescheduled on a "greener" node (exercise 10 "strategy 2").
3. **HPA**: scale replicas on CPU or custom metrics.
4. **Two Deployments (`forecaster-full`, `forecaster-eco`) of one image behind one Service, scaled by a controller.**

## Decision
Option 4. The controller polls the signal and applies `decide()` with hysteresis. When the decision changes it switches **make-before-break**: scale the target to 1, wait until it is Ready, then scale the other to 0. The Service selects only `app=forecaster`, so traffic follows the Ready pods. A `preStop: sleep 10` and a readiness probe close the gap while endpoints update.

## Consequences
- The switch is a **visible Kubernetes action** (replica counts, controller logs, Grafana), which proves "redeploys automatically based on carbon intensity", unlike option 1, where only a log line changes.
- No downtime: measured by loadgen (0 failed requests) and asserted in CI.
- Option 2 was rejected: evicting the only replica causes downtime (SLO breach) and needs a 3-node cluster. It is listed as future work (with a second replica and a PodDisruptionBudget).
- HPA reacts to load, not to carbon; it could be combined later (scale eco on load).
- The controller needs RBAC (namespaced Role: `get/patch` on deployments, deployments/scale, cronjobs). This is narrower than exercise 10's node-patching ClusterRole.
- During a switch both profiles run for a few seconds (briefly double resources).

## Sustainability note
At high intensity the eco profile uses ~20× less CPU time per request (see ADR 6). Shifting *how much* compute we do, rather than *where*, works even on a single node.
