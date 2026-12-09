# TitleRouter

TitleRouter is a digital-library intake service that classifies article and
book titles into subject domains. Confident predictions can be routed
automatically; low-confidence predictions are intended for human review.

## Status

Phase 1 is complete; the Phase 2 baseline, calibrated review flow, and local
kind API are implemented. The
approved, pinned Open arXiv source uses an item-level CC0/plain-CC-BY filter
and an eight-label category mapping in `params.yaml`. Preparation produces
2,766 train, 395 validation, 790 test, and 400 drift rows. The champion model
is in local MLflow; the API is deployed to kind with two ready replicas.
Offline tests use a small synthetic fixture. Dataset details
and license notes are in
[`docs/data.md`](docs/data.md); generated data stay local and out of Git.

The initial DVC/MLflow/FastAPI/Kubernetes patterns are adapted from
[`darkmanltu/MLOPS_LAB`](https://github.com/darkmanltu/MLOPS_LAB). TitleRouter
specific behavior and any deviations are tracked in
[`docs/architecture.md`](docs/architecture.md).

## Repository layout

- `data/` — DVC-managed raw and generated data
- `docs/` — requirements, architecture, and data source decisions
- `k8s/` — local MLflow deployment for kind
- `scripts/` — local cluster bootstrap, port-forwards, and kind deployment
- `src/data/` — preparation and split logic
- `src/train/`, `src/evaluate/`, `src/serving/` — baseline, quality gate, and API
- `tests/` — data-contract tests and synthetic fixtures
- `.github/workflows/` — CI workflow

## Prerequisites

- Python 3.12
- Docker with a working daemon
- `kind` and `kubectl`
- Git

## Local development

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
python -m dvc repro prepare
python -m pytest -q
```

The fixture data is synthetic and is checked in only to make the preparation
stage reproducible offline. The approved real-data preparation requires
Hugging Face access. To train, evaluate, and register the baseline in local
MLflow, start the cluster and keep the port-forward running in another
terminal, then run `python -m dvc repro train evaluate`.

Generated data, model files, local environments, and the tutorial directory
are git-ignored.

## Local MLflow in kind

The bootstrap script reuses the `mlops` kind cluster if it exists, creates it
otherwise, and applies the local MLflow deployment idempotently:

```bash
./scripts/bootstrap.sh
```

In another terminal, keep the MLflow port-forward running:

```bash
./scripts/port-forward-mlflow.sh
```

Then open <http://127.0.0.1:5001>. This local development deployment has no
authentication and must not be exposed outside the machine.

## Local API in kind

With the champion registered in local MLflow, build and deploy the API image
directly into the existing kind cluster. The script uses `kind load`; it does
not push the image to an external registry:

```bash
./scripts/deploy-local.sh
```

In another terminal:

```bash
./scripts/port-forward-titlerouter.sh
curl http://127.0.0.1:8000/health
curl -X POST http://127.0.0.1:8000/predict \
  -H 'Content-Type: application/json' \
  -d '{"title":"Quantum field theory and particle physics"}'
```

The API exposes `/metrics` for Prometheus and `/review` for pending low-
confidence predictions. Submit corrected labels with `POST /review/{review_id}`.
The review queue is persisted in a local PVC. These endpoints are unauthenticated
and are for the isolated local cluster only.

## Phase 3 observability and operations

The local monitoring assets include a Prometheus/Grafana dashboard, latency
and review-share alerts, a manual Evidently comparison, and a CPU HPA. The
single-node kind cluster already runs MLflow and the API; check its available
memory before installing the monitoring stack. Helm is required:

```bash
./scripts/install-monitoring.sh
./scripts/install-metrics-server.sh
kubectl --context kind-mlops apply -f k8s/base/hpa.yaml
```

Generate and publish the prepared-dataset drift report:

```bash
python -m pip install -r requirements-drift.txt
python -m src.drift.report
./scripts/publish-drift-metrics.sh
```

For alert demonstrations, keep the API and Prometheus port-forwards running:

```bash
python scripts/demo-review-alert.py
python scripts/demo-drift-alert.py
```

The review-alert helper removes only the rows it generated. The drift-alert
helper restores the real prepared-set summary after firing. Generate the
submission report after collecting final evidence:

```bash
python -m scripts.generate_phase3_report
```

For an NFR measurement, run the load generator inside the cluster so requests
go through the Kubernetes Service and can reach all replicas:

```bash
./scripts/run-load-test-in-cluster.sh
```

See [`docs/runbook.md`](docs/runbook.md) for dashboard access, alert
interpretation, policy verification, recovery, and rollback commands.

## Project requirements

See [`docs/requirements.md`](docs/requirements.md) for functional and
non-functional targets and their evidence. See [`docs/model_card.md`](docs/model_card.md)
for the baseline model and calibration results.
