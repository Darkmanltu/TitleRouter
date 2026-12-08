# TitleRouter

TitleRouter is a digital-library intake service that classifies article and
book titles into subject domains. Confident predictions can be routed
automatically; low-confidence predictions are intended for human review.

## Status

Phase 1 foundation is in progress. The team approved a pinned Open arXiv
dataset revision and a restrictive item-level license filter; the DVC source
and eight-label category mapping are configured in `params.yaml`. The approved
source preparation has passed, producing 2,766 train, 395 validation, 790 test,
and 400 drift rows. Offline tests use a small synthetic fixture, and local
MLflow in kind is healthy. Dataset details and license notes are in
[`docs/data.md`](docs/data.md); generated data stay local and out of Git.

The initial DVC/MLflow/FastAPI/Kubernetes patterns are adapted from
[`darkmanltu/MLOPS_LAB`](https://github.com/darkmanltu/MLOPS_LAB). TitleRouter
specific behavior and any deviations are tracked in
[`docs/architecture.md`](docs/architecture.md).

## Repository layout

- `data/` — DVC-managed raw and generated data
- `docs/` — requirements, architecture, and data source decisions
- `k8s/` — local MLflow deployment for kind
- `scripts/` — local cluster bootstrap and MLflow port-forward
- `src/data/` — preparation and split logic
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
stage reproducible offline. Real source data will be configured only after the
dataset and licensing approach in `docs/data.md` is approved. Generated data,
model files, local environments, and the tutorial directory are git-ignored.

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

## Project requirements

See [`docs/requirements.md`](docs/requirements.md) for functional and
non-functional targets and their planned evidence.
