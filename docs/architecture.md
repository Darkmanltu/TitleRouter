# Target architecture

## Overview

The target system prepares DVC-tracked data, trains and evaluates models, and
logs results to MLflow. A FastAPI service loads the promoted model from the
MLflow registry. Low-confidence predictions are sent to a review queue. CI
validates code and model quality before building and scanning a container image
for deployment to a Kubernetes cluster.

The implementation adapts the pipeline and local Kubernetes approach from
[`darkmanltu/MLOPS_LAB`](https://github.com/darkmanltu/MLOPS_LAB).
The DVC preparation stage supports local CSV fixtures for offline tests and a
pinned, license-filtered Hugging Face stream for the approved Open arXiv source.
The existing U2-specific AG News assumptions are not carried forward as
TitleRouter data.

```text
Open datasets --DVC--> prepared data --train/evaluate--> MLflow tracking + registry
                                                        |  @champion
                                                        v
GitHub Actions: lint, tests, DVC quality gate, local image build (no push)
                                                        |
                                                        v
Kubernetes
  titlerouter:  FastAPI inference, review queue, health and metrics endpoints
  mlflow:       MLflow tracking server and model registry
  monitoring:   Prometheus, Grafana, and alerting
```

## Planned components

- **Data and training:** DVC pipeline for preparation, TF-IDF/Logistic
  Regression training, and evaluation; model artifacts and run evidence are
  logged to local MLflow.
- **Phase 1 data preparation:** retain approved-license title/category records,
  map the eight supported labels, deduplicate titles, create chronological
  splits (falling back to deterministic stratification if needed for class
  coverage), and keep 2026 titles in a separate drift set. Offline fixture
  tests use deterministic stratified splits.
- **Model management:** MLflow tracking and registry, with a `champion` alias
  for the model used by the service.
- **Inference and review:** FastAPI prediction endpoint, confidence-based
  review routing persisted in SQLite, health checks, and Prometheus metrics.
- **Platform:** local kind deployment with two non-root API replicas, health
  probes, resource limits, read-only root filesystems, and no external image
  push.
- **Observability:** Prometheus and Grafana dashboards, alerts, and a drift
  report. The API exposes request/error/latency, review, class, and latest
  Evidently drift-summary metrics. The manual report compares the training set
  with the prepared drift set; it is not a continuous live-traffic monitor.
- **Delivery:** GitHub Actions for linting, tests, real-data model quality gate,
  and container build. Images are not pushed externally.

Phase 3 adds Helm values and manifests for a resource-limited local
kube-prometheus-stack, a ServiceMonitor, Prometheus alert rules, a Grafana
dashboard, an optional metrics-server/HPA path, and a standard-library load
test. The monitoring stack is an opt-in install because the existing single
kind node also hosts MLflow and both API replicas.

## Decisions and limitations

The supplied base is `darkmanltu/MLOPS_LAB`; its AG News training and serving
behavior is not treated as a finished TitleRouter implementation. The approved
dataset, item-level license policy, and label mapping are documented in
`docs/data.md`. The review threshold is calibrated and documented in
`docs/model_card.md`. The local MLflow bootstrap uses SQLite and a persistent
volume for development only; the MLflow endpoint has no authentication and
must not be exposed outside the local machine. The API review endpoint is also
unauthenticated and is restricted to the existing local kind cluster. Images
are loaded into kind locally and are not pushed to an external registry.
