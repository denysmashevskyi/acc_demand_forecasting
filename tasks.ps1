<#
GreenCast task runner for Windows PowerShell (our "Makefile").

Usage:  .\tasks.ps1 <task>        e.g.  .\tasks.ps1 build ; .\tasks.ps1 deploy ; .\tasks.ps1 forward

  setup         create .venv and install the dev requirements
  test          ruff + pytest (unit tests)
  build         build the 4 images inside Minikube (tag = git short SHA)
  deploy        kubectl apply -k deploy/k8s, switch images to the new tag, wait for rollouts
  forward       start port-forwards in the background (8080 API, 8000 signal, 3000 Grafana, 9090 Prometheus, 8001 loadgen)
  stop-forward  stop them
  e2e           run the end-to-end switch test against the port-forwards
  spike | clean | auto   control the carbon signal
  status        kubectl get deploy,pods,cronjob
  logs          follow the controller logs
  teardown      delete everything GreenCast created in the cluster

If scripts are blocked, run once:  Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
#>
param(
    [Parameter(Position = 0)][string]$Task = "help",
    [string]$Tag = ""
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

# minikube is installed in Program Files but not always on PATH in an already-open terminal.
if (-not (Get-Command minikube -ErrorAction SilentlyContinue)) {
    $env:Path += ";C:\Program Files\Kubernetes\Minikube"
}

# image name -> folder in services/
$Services = [ordered]@{
    "forecaster"    = "forecaster"
    "carbon-signal" = "carbon_signal"
    "controller"    = "controller"
    "loadgen"       = "loadgen"
}
# Deployments that deploy waits for
$Deployments = @("forecaster-full", "forecaster-eco", "carbon-signal", "carbon-controller", "loadgen", "prometheus", "grafana")
# local port -> what to forward (tasks.ps1 forward)
$Forwards = [ordered]@{
    "8080" = "svc/forecaster 8080:8000"
    "8000" = "svc/carbon-signal 8000:8000"
    "3000" = "svc/grafana 3000:3000"
    "9090" = "svc/prometheus 9090:9090"
    "8001" = "deploy/loadgen 8001:8000"
}
$Python = ".\.venv\Scripts\python.exe"
$TagFile = ".build-tag"   # the last built tag, so deploy knows what to roll out

# Run a native command and stop if it fails (PowerShell 5.1 does not do this by itself).
# Tools like minikube print progress on stderr; "Continue" stops PowerShell from treating that as an error.
# Success or failure is decided by the exit code only.
function Invoke-Native {
    param([Parameter(ValueFromRemainingArguments = $true)][string[]]$CommandLine)
    $ErrorActionPreference = "Continue"
    & $CommandLine[0] $CommandLine[1..($CommandLine.Length - 1)]
    if ($LASTEXITCODE -ne 0) { throw "Command failed ($LASTEXITCODE): $($CommandLine -join ' ')" }
}

# Tag = git short SHA. With uncommitted changes add a timestamp, so every build gets a new tag
# (with imagePullPolicy: Never, re-using a tag would leave old pods running the old image).
function Get-NewTag {
    if ($Tag) { return $Tag }
    $sha = (git rev-parse --short HEAD).Trim()
    if (git status --porcelain) { return "$sha-dirty-$(Get-Date -Format HHmmss)" }
    return $sha
}

function Invoke-Setup {
    Invoke-Native py -3.11 -m venv .venv
    Invoke-Native $Python -m pip install --upgrade pip
    Invoke-Native $Python -m pip install -r requirements-dev.txt
}

function Invoke-Test {
    Invoke-Native $Python -m ruff check .
    Invoke-Native $Python -m pytest -q
}

function Invoke-Build {
    $t = Get-NewTag
    foreach ($name in $Services.Keys) {
        $image = "greencast/${name}:$t"
        Write-Host "==> building $image" -ForegroundColor Cyan
        # Builds directly inside the Minikube node (containerd), no registry needed.
        Invoke-Native minikube image build -t $image "services/$($Services[$name])"
        # minikube can exit with 0 even when the build failed, so check that the image really exists.
        if (-not ((minikube image ls) -match [regex]::Escape("greencast/${name}:$t"))) {
            throw "Build of $image failed (see the output above)"
        }
    }
    Set-Content -Path $TagFile -Value $t
    Write-Host "Built tag $t" -ForegroundColor Green
}

function Invoke-Deploy {
    $t = if ($Tag) { $Tag } elseif (Test-Path $TagFile) { (Get-Content $TagFile).Trim() } else { "dev" }
    Write-Host "==> applying deploy/k8s (images tag $t)" -ForegroundColor Cyan
    # The manifests use the placeholder tag ":dev". Render them with kustomize, put in the tag we built,
    # and apply the result (same as kubectl apply -k, plus the tag replacement).
    $manifests = (kubectl kustomize deploy/k8s/) -replace "(image: greencast/[a-z-]+):dev", "`$1:$t"
    if ($LASTEXITCODE -ne 0) { throw "kubectl kustomize failed" }
    $manifests | kubectl apply -f -
    if ($LASTEXITCODE -ne 0) { throw "kubectl apply failed" }
    foreach ($d in $Deployments) {
        Invoke-Native kubectl rollout status "deployment/$d" --timeout=240s
    }
    Invoke-Status
}

function Invoke-Forward {
    Invoke-StopForward
    foreach ($port in $Forwards.Keys) {
        $forwardArgs = $Forwards[$port] -split " "
        # A port-forward to a Service sticks to ONE pod and exits when that pod goes away
        # (e.g. full is scaled to 0 after a switch). The loop simply starts it again.
        Start-Job -Name "pf-$port" -ArgumentList (, $forwardArgs) -ScriptBlock {
            param($a)
            while ($true) { kubectl port-forward @a *> $null; Start-Sleep -Seconds 1 }
        } | Out-Null
    }
    Start-Sleep -Seconds 3
    Write-Host "Port-forwards running in the background of THIS PowerShell window (keep it open):"
    Write-Host "  Forecast API     http://localhost:8080/forecast?sku=SKU-01"
    Write-Host "  Carbon signal    http://localhost:8000/"
    Write-Host "  Grafana          http://localhost:3000/   (admin / admin to edit)"
    Write-Host "  Prometheus       http://localhost:9090/"
    Write-Host "  Loadgen metrics  http://localhost:8001/metrics"
}

function Invoke-StopForward {
    Get-Job -Name "pf-*" -ErrorAction SilentlyContinue | Stop-Job -PassThru | Remove-Job
}

function Invoke-E2E {
    Invoke-Native $Python tests/e2e/switch_test.py --api http://localhost:8080 --signal http://localhost:8000 --loadgen http://localhost:8001
}

function Invoke-Signal([string]$action) {
    Invoke-RestMethod "http://localhost:8000/$action"
}

function Invoke-Status {
    kubectl get deploy,pods,cronjob -o wide
}

switch ($Task) {
    "setup" { Invoke-Setup }
    "test" { Invoke-Test }
    "build" { Invoke-Build }
    "deploy" { Invoke-Deploy }
    "forward" { Invoke-Forward }
    "stop-forward" { Invoke-StopForward }
    "e2e" { Invoke-E2E }
    "spike" { Invoke-Signal "spike" }
    "clean" { Invoke-Signal "clean" }
    "auto" { Invoke-Signal "auto" }
    "status" { Invoke-Status }
    "logs" { kubectl logs -f deployment/carbon-controller }
    "teardown" { Invoke-StopForward; kubectl delete -k deploy/k8s/ --ignore-not-found }
    default { Get-Help $PSCommandPath; Write-Host "Unknown or missing task: '$Task'" }
}
