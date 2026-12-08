# Target architecture

## Overview

The target system prepares DVC-tracked data, trains and evaluates models, and
logs results to MLflow. A FastAPI service loads the promoted model from the
MLflow registry. Low-confidence predictions are sent to a review queue. CI
validates code and model quality before building and scanning a container image
for deployment to a Kubernetes cluster.

The current Phase 1 implementation adapts the pipeline and local Kubernetes
approach from [`darkmanltu/MLOPS_LAB`](https://github.com/darkmanltu/MLOPS_LAB).
The DVC preparation stage supports local CSV fixtures for offline tests and a
pinned, license-filtered Hugging Face stream for the approved Open arXiv source.
The existing U2-specific AG News assumptions are not carried forward as
TitleRouter data.

```text
Open datasets --DVC--> prepared data --train/evaluate--> MLflow tracking + registry
                                                        |  @champion
                                                        v
GitHub Actions: lint, tests, quality gate, image scan, build, publish
                                                        |
                                                        v
Kubernetes
  titlerouter:  FastAPI inference, review queue, health and metrics endpoints
  mlflow:       MLflow tracking server and model registry
  monitoring:   Prometheus, Grafana, and alerting
```

## Planned components

- **Data and training:** DVC pipeline for preparation, training, and evaluation;
  TF-IDF with logistic regression is the planned baseline.
- **Phase 1 data preparation:** retain approved-license title/category records,
  map the eight supported labels, deduplicate titles, create chronological
  splits (falling back to deterministic stratification if needed for class
  coverage), and keep 2026 titles in a separate drift set. Offline fixture
  tests use deterministic stratified splits.
- **Model management:** MLflow tracking and registry, with a `champion` alias
  for the model used by the service.
- **Inference and review:** FastAPI prediction endpoint, confidence-based
  review routing, health checks, and Prometheus metrics.
- **Platform:** Kubernetes deployment with health probes and resource limits.
- **Observability:** Prometheus and Grafana dashboards, alerts, and a drift
  report.
- **Delivery:** GitHub Actions for linting, tests, quality checks, image build,
  and vulnerability scanning.

## Decisions pending

The supplied base is `darkmanltu/MLOPS_LAB`; its AG News training and serving
behavior is not treated as a finished TitleRouter implementation. The approved
dataset, item-level license policy, and label mapping are documented in
`docs/data.md`; the later model threshold and application deployment values
remain pending. The local MLflow bootstrap uses SQLite and a persistent volume
for development only; the MLflow endpoint has no authentication and must not
be exposed outside the local machine.
