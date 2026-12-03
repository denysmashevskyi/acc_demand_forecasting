# ADR 4: Deployment on Minikube; CI/CD with kind on GitHub-hosted runners

**Status:** accepted · **Date:** 2026-12-03

## Context
The owner develops on a Windows 11 laptop (Minikube, docker driver, containerd runtime). The course's CI/CD exercise (9) uses a self-hosted runner. The repository will be public for grading, and the deadline is one day away.

## Decision
- **Local:** single-node Minikube with plain YAML applied by `kubectl apply -k deploy/k8s/` (kustomize is built into kubectl and lets the Grafana dashboard JSON be a normal file). Images are built inside Minikube (`minikube image build`; `minikube docker-env` does not work with containerd), tagged with the git SHA, with `imagePullPolicy: Never`. The task runner is `tasks.ps1` (PowerShell).
- **CI/CD:** GitHub Actions on **hosted** `ubuntu-latest` runners. Job `test` (ruff + pytest) → job `e2e-kind`: creates a fresh **kind** cluster, builds and loads the 4 images, deploys everything, and runs the end-to-end switch test. Every push to `main` is therefore deployed to a fresh Kubernetes cluster and verified.
- **No self-hosted runner:** it would run on a Windows laptop that is often off. A self-hosted runner on a **public** repo can execute code from forks' pull requests on the owner's machine (a security risk). And it would cost setup time we don't have.

## Consequences
- CI proves the dynamic behaviour reproducibly on every push. The local cluster is updated by hand (`.\tasks.ps1 deploy`).
- The natural next step (exercise 9) is a self-hosted runner, or GitOps (Argo CD/Flux) pulling the GHCR images, for continuous deployment to a persistent cluster.
- **Containers vs serverless:** serverless (e.g. Cloud Run, Lambda) would scale to zero and could be greener when idle, but cold starts (loading statsmodels/pandas) would break the latency SLO and make the demo non-deterministic, and "switching profiles" would become a routing rule we can't show on a laptop. Serverless would win for spiky, low-volume traffic.

## Sustainability note
Images are small Python slim images; the kind cluster lives only for the CI job (~5 min). Prometheus keeps 2 h of data and every workload has small resource requests, sized for a 6 GB laptop.
