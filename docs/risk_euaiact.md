# TitleRouter Risk and EU AI Act Notes

## Intended purpose and affected parties

TitleRouter suggests one of eight academic subject domains for English-language
paper titles and can route uncertain predictions to a human editor. A platform
operator maintains the service; intake and subject editors review its
suggestions. The classifier is advisory and does not make decisions about
people, access to services, employment, education, or other individual rights.

## Preliminary risk view

Based on the current narrowly scoped use, the system appears to be a
low/minimal-risk administrative classification aid rather than a high-risk
system under the EU AI Act. This is a project-level preliminary assessment,
not legal advice or a formal conformity determination. Reassess the
classification before changing its intended purpose, users, data, or
deployment context.

The dataset consists of public academic metadata and does not intentionally
use personal data. Only explicitly approved CC0 and plain CC BY records are
retained; attribution obligations for CC BY remain. Source selection can
nonetheless bias domain representation and does not establish that the model
generalizes to books, non-academic submissions, non-English titles, or the
broader library intake population.

## Main risks and controls

| Risk | Current control | Remaining limitation |
| --- | --- | --- |
| Incorrect or overconfident label | Validation-calibrated review threshold; editor correction workflow; macro-F1 and per-class evaluation | High-confidence errors remain possible; test error among accepted predictions was 30.02% |
| Uneven performance across domains | Per-class F1 in evaluation and model card | Computer science was the weakest class (F1 0.4921) |
| Dataset/label distribution changes | Evidently title-feature report, drift metric, and review-share alert configuration | Current drift report compares a prepared 2026 set with training data; it is not continuous or labeled accuracy monitoring |
| Unauthorized access or misuse | Local kind deployment, non-root/read-only API container, restricted Pod Security Admission | API, MLflow, and review endpoint are unauthenticated; local-only use is mandatory |
| License non-compliance | Explicit CC0/plain-CC-BY filter and documented source mapping | Attribution and source terms still apply to retained data |
| Model rollback failure | MLflow alias and Kubernetes rollout rollback procedures | Rollback still requires a known-good prior model/image and operator action |

Human review remains necessary for consequential catalog decisions. Do not use
confidence as a guarantee of correctness or use this baseline outside its
documented scope.
