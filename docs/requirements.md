# Requirements and traceability

Version 1.0 — initial targets from the project execution plan. Targets marked
with an asterisk are provisional and must be confirmed against measured results.

| ID | Requirement | Initial target | Test / evidence |
| --- | --- | --- | --- |
| FR1 | `POST /predict` returns a subject domain and confidence for a title. | Fixed JSON schema | API end-to-end test |
| FR2 | Low-confidence predictions are routed to human review. | Threshold `T` to be calibrated | API end-to-end test and demo |
| FR3 | A reviewer can submit a corrected label. | `POST /review/{id}` | API end-to-end test |
| FR4 | The service loads the model through the MLflow registry alias. | `models:/titlerouter@champion` | Startup test |
| NFR1 | Held-out model quality, measured by macro-F1. | >= 0.80* | CI quality gate and MLflow metric |
| NFR2 | `/predict` p95 latency under load. | < 100 ms at 20 rps* | Load test and Grafana |
| NFR3 | Recovery after pod loss. | < 60 seconds* | Cluster test and runbook evidence |
| NFR4 | Share of traffic routed for review. | <= 25%* | Metric and Grafana panel |
| NFR5 | Drift detection. | Alert when drift share > 0.3* | Drift report and alert evidence |
| NFR6 | Security. | Non-root; zero critical Trivy findings; no secrets in Git | CI scan and repository check |
| NFR7 | Reproducibility. | `dvc repro` and documented cluster bootstrap | Fresh-start run-through |

## Scope and assumptions

- Intended users are intake editors, subject editors, and the platform operator.
- The initial data scope is English-language titles; exact datasets and licences
  have not yet been selected.
- The approved Open arXiv model label set contains eight supported academic
  subject domains; unmapped categories are excluded instead of assigned to an
  `other` class.
- The system is intended as a decision-support and routing aid, not as a
  substitute for editorial review.
- Thresholds and quality targets are starting points. Record any changes and
  their evidence here before treating them as acceptance criteria.

## Phase 1 acceptance checks

| ID | Check | Evidence |
| --- | --- | --- |
| P1-1 | Repository contains the planned starter layout and project setup instructions. | `README.md`, `src/`, `tests/`, `docs/`, `k8s/`, `scripts/`, and `.github/workflows/` |
| P1-2 | Data preparation validates required fields, labels, license filtering, and splits. | Passed: five focused offline fixture tests; approved-source DVC output contains 2,766 train, 395 validation, 790 test, and 400 drift rows. The selected approved records contain no examples for the former `other` label, so it is excluded from the model taxonomy. |
| P1-3 | The approved real dataset, license, category mapping, and drift source are documented before download. | Approved and pinned in `params.yaml`; source terms, row-level license filter, and taxonomy are documented in `docs/data.md`. |
| P1-4 | Local MLflow bootstrap is repeatable and its UI can be reached with port-forwarding. | Passed: repeated `scripts/bootstrap.sh` rollout succeeded; `/health` returned `OK` and the UI returned HTTP 200 through port-forward. |

## Traceability updates

For each requirement, replace the planned evidence with the actual test name,
artifact, dashboard, or run link as implementation proceeds.
