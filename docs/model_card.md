# TitleRouter Baseline Model Card

## 1. Model overview

The Phase 2 champion candidate is a scikit-learn pipeline with word-level TF-IDF
features and multinomial Logistic Regression. The model was registered in local
MLflow as `titlerouter` version 2 on the latest DVC reproduction and promoted
to the `champion` alias after passing the revised quality gate.

## 2. Intended use

Classify English academic paper titles into the eight supported arXiv subject
domains and route uncertain predictions for editorial review. The prediction
is a decision-support signal, not an authoritative description of a paper.

## 3. Out-of-scope use

Do not use the model to classify full abstracts, books, non-English titles,
people, or topics outside the configured taxonomy. Do not treat confidence as
a guarantee of correctness or use output as the sole basis for a consequential
decision.

## 4. Training data

Training used the pinned `open-index/open-arxiv` revision and selected 2024–2025
monthly shards. Only rows with explicit CC0 or plain CC BY item-level licenses
were retained. Eight category-prefix mappings are listed in
[`data.md`](data.md); categories outside the configured taxonomy are excluded.
The time-ordered preparation produced 2,766 training, 395 validation, and 790
test titles, with 400 separate 2026 drift titles. Generated records stay local
and are not committed.

## 5. Training procedure

The DVC `train` stage compares six TF-IDF/Logistic Regression candidates on an
internal stratified holdout taken only from the training split. It then fits
the selected parameters on the full training split and logs the model,
parameters, and candidate metrics to MLflow. The best internal tuning
macro-F1 was 0.6034.

## 6. Evaluation and quality gate

The temporal test split is held out from parameter selection and threshold
calibration. The latest registered model scored 0.6276 macro-F1, 0.6281
weighted-F1, and 0.6266 accuracy on that split. The revised minimum macro-F1
gate is 0.60.

| Domain | Test F1 |
| --- | ---: |
| biology | 0.6125 |
| computer_science | 0.4921 |
| economics | 0.5114 |
| engineering | 0.6077 |
| finance | 0.7294 |
| mathematics | 0.7234 |
| physics | 0.7716 |
| statistics | 0.5727 |

The provisional 0.80 macro-F1 target was not supported by this title-only
baseline. The 0.60 gate is an evidence-based interim target, not a claim that
the original target is impossible for future models.

## 7. Calibration and review routing

The review threshold is **0.2604959154**, calibrated on validation predictions
to keep the observed review share at or below 25%. Validation review share was
24.81%; temporal test review share was 19.87%. The accepted-prediction error
rate on test was 30.02%. Expected calibration error was 0.2021 on validation
and 0.2164 on test. The reliability plot is logged as an MLflow evaluation
artifact.

## 8. Limitations and known risks

Titles are short and often ambiguous; label groups overlap semantically and
some categories are much harder than others. The weakest test-domain F1 was
0.4921 for computer science. The source represents arXiv submissions, not the
broader library intake population, and the selected license filter may add
selection bias. Review routing does not catch every high-confidence error.

## 9. Ethical and legal considerations

The model uses paper titles and arXiv categories, not personal data. Only
explicit CC0 and plain CC BY rows were retained; excluded license variants are
not treated as approved. CC BY attribution obligations remain applicable to
retained source material. The service is intended for human-supervised
classification and must not be exposed outside the local development cluster
without authentication and a privacy/security review.

## 10. Monitoring and maintenance

Track macro-F1, per-domain F1, calibration error, review share, and prediction
class distribution. Re-evaluate the threshold and quality gate after changes
to the source revision, shard selection, taxonomy, or training features.
Promote a new model only after it passes the configured quality gate; retain
the prior MLflow version for rollback.

The current Evidently report compares title-derived features and label
distribution in the training reference (2,766 rows) with the prepared 2026
drift set (400 rows). It found 2 of 7 features drifted (share 0.2857), below
the configured 0.30 alert threshold. This report is a fixed dataset comparison,
not continuous monitoring of live inference traffic.

## 11. Reproducibility

The source revision, selected shards, category mapping, model candidates,
review threshold, and quality gate are in `params.yaml`. `dvc repro train
evaluate` reproduces the model and evaluation when the local MLflow endpoint is
available. Model binaries are stored in DVC's local cache and the MLflow
registry, not in Git.
