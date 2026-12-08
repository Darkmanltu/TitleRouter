from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

import joblib
import mlflow
import numpy as np
import pandas as pd
import yaml
from matplotlib import pyplot as plt
from mlflow import MlflowClient
from sklearn.metrics import confusion_matrix

from src.train.model import (
    classification_metrics,
    reliability_bins,
    select_review_threshold,
)


def _review_summary(
    truth: pd.Series,
    prediction: np.ndarray,
    confidence: np.ndarray,
    threshold: float,
) -> dict[str, float]:
    reviewed = confidence < threshold
    accepted = ~reviewed
    error_rate = (
        float(np.mean(prediction[accepted] != truth.to_numpy()[accepted]))
        if accepted.any()
        else 0.0
    )
    return {
        "threshold": float(threshold),
        "review_rate": float(np.mean(reviewed)),
        "accepted_error_rate": error_rate,
    }


def _save_reliability_plot(
    bins: list[dict[str, float | int]], output_path: Path
) -> None:
    plt.switch_backend("Agg")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure, axis = plt.subplots(figsize=(6, 6))
    axis.plot([0, 1], [0, 1], linestyle="--", color="gray", label="Perfect calibration")
    if bins:
        axis.plot(
            [float(item["mean_confidence"]) for item in bins],
            [float(item["accuracy"]) for item in bins],
            marker="o",
            label="Validation",
        )
    axis.set(
        title="Top-class confidence reliability",
        xlabel="Mean predicted confidence",
        ylabel="Observed accuracy",
        xlim=(0, 1),
        ylim=(0, 1),
    )
    axis.grid(alpha=0.25)
    axis.legend(loc="best")
    figure.tight_layout()
    figure.savefig(output_path, dpi=150)
    plt.close(figure)


def evaluate(config: dict[str, Any], output_dir: Path) -> dict[str, Any]:
    settings = config["evaluate"]
    train_settings = config["train"]
    model_dir = Path(train_settings.get("output_dir", "data/models"))
    metadata = json.loads((model_dir / "run.json").read_text(encoding="utf-8"))
    model = joblib.load(model_dir / "model.joblib")
    labels = [str(label) for label in config["prepare"]["allowed_labels"]]
    validation = pd.read_csv(
        settings.get("validation_data", "data/processed/validation.csv")
    )
    test = pd.read_csv(settings.get("test_data", "data/processed/test.csv"))
    tracking_uri = os.environ.get(
        "MLFLOW_TRACKING_URI", str(train_settings["tracking_uri"])
    )
    mlflow.set_tracking_uri(tracking_uri)
    client = MlflowClient(tracking_uri=tracking_uri)

    validation_prediction = model.predict(validation["title"])
    validation_probabilities = model.predict_proba(validation["title"])
    validation_confidence = validation_probabilities.max(axis=1)
    recommended = select_review_threshold(
        validation["label"],
        validation_prediction,
        validation_confidence,
        float(settings["max_review_rate"]),
    )
    configured_threshold = settings.get("review_threshold")
    threshold = (
        float(configured_threshold)
        if configured_threshold is not None
        else recommended["threshold"]
    )

    test_prediction = model.predict(test["title"])
    test_probabilities = model.predict_proba(test["title"])
    test_confidence = test_probabilities.max(axis=1)
    validation_metrics = classification_metrics(
        validation["label"].to_numpy(), validation_prediction, labels
    )
    test_metrics = classification_metrics(test["label"].to_numpy(), test_prediction, labels)
    validation_review = _review_summary(
        validation["label"], validation_prediction, validation_confidence, threshold
    )
    test_review = _review_summary(
        test["label"], test_prediction, test_confidence, threshold
    )
    validation_ece, reliability = reliability_bins(
        validation["label"].to_numpy(),
        validation_prediction,
        validation_confidence,
        int(settings.get("calibration_bins", 10)),
    )
    test_ece, _ = reliability_bins(
        test["label"].to_numpy(),
        test_prediction,
        test_confidence,
        int(settings.get("calibration_bins", 10)),
    )
    minimum_macro_f1 = float(settings["quality_gate"]["min_macro_f1"])
    quality_gate_passed = test_metrics["macro_f1"] >= minimum_macro_f1
    results = {
        "model": {
            "name": metadata["model_name"],
            "version": metadata["model_version"],
            "training_run_id": metadata["run_id"],
        },
        "quality_gate": {
            "minimum_test_macro_f1": minimum_macro_f1,
            "test_macro_f1": test_metrics["macro_f1"],
            "passed": quality_gate_passed,
        },
        "calibration": {
            "recommended_threshold": recommended["threshold"],
            "effective_threshold": threshold,
            "target_max_review_rate": float(settings["max_review_rate"]),
            "validation_ece": validation_ece,
            "test_ece": test_ece,
            "reliability_bins": reliability,
        },
        "validation": {
            **validation_metrics,
            "review": validation_review,
        },
        "test": {
            **test_metrics,
            "review": test_review,
        },
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    metrics_path = output_dir / "evaluation.json"
    metrics_path.write_text(
        json.dumps(results, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    confusion_path = output_dir / "confusion_matrix.csv"
    pd.DataFrame(
        confusion_matrix(test["label"], test_prediction, labels=labels),
        index=labels,
        columns=labels,
    ).to_csv(confusion_path, index_label="actual")
    reliability_path = output_dir / "reliability.png"
    _save_reliability_plot(reliability, reliability_path)
    policy_path = output_dir / "review_policy.json"
    policy_path.write_text(
        json.dumps(
            {
                "threshold": threshold,
                "max_review_rate": float(settings["max_review_rate"]),
                "calibration_source": "validation",
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )

    with mlflow.start_run(
        run_name=f"evaluate-{metadata['model_name']}-v{metadata['model_version']}"
    ):
        mlflow.set_tags(
            {
                "model_name": metadata["model_name"],
                "model_version": metadata["model_version"],
                "training_run_id": metadata["run_id"],
                "phase": "phase-2",
            }
        )
        mlflow.log_params(
            {
                "review_threshold": threshold,
                "max_review_rate": float(settings["max_review_rate"]),
                "min_macro_f1": minimum_macro_f1,
            }
        )
        logged_metrics = {
            "validation_macro_f1": validation_metrics["macro_f1"],
            "validation_weighted_f1": validation_metrics["weighted_f1"],
            "validation_accuracy": validation_metrics["accuracy"],
            "test_macro_f1": test_metrics["macro_f1"],
            "test_weighted_f1": test_metrics["weighted_f1"],
            "test_accuracy": test_metrics["accuracy"],
            "validation_ece": validation_ece,
            "test_ece": test_ece,
            "validation_review_rate": validation_review["review_rate"],
            "test_review_rate": test_review["review_rate"],
            "test_accepted_error_rate": test_review["accepted_error_rate"],
        }
        for label in labels:
            logged_metrics[f"test_f1_{label}"] = test_metrics["per_class"][label]["f1"]
        mlflow.log_metrics(logged_metrics)
        mlflow.log_artifacts(str(output_dir))

    version = metadata["model_version"]
    model_name = metadata["model_name"]
    client.set_model_version_tag(model_name, version, "review_threshold", str(threshold))
    client.set_model_version_tag(
        model_name, version, "test_macro_f1", str(test_metrics["macro_f1"])
    )
    client.set_model_version_tag(
        model_name, version, "quality_gate_passed", str(quality_gate_passed).lower()
    )
    if quality_gate_passed:
        client.set_registered_model_alias(model_name, "champion", version)

    print(
        f"test macro-F1={test_metrics['macro_f1']:.4f}, "
        f"review threshold={threshold:.4f}, "
        f"validation review rate={validation_review['review_rate']:.3f}, "
        f"quality gate {'passed' if quality_gate_passed else 'failed'}"
    )
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the TitleRouter baseline")
    parser.add_argument("--config", type=Path, default=Path("params.yaml"))
    parser.add_argument("--output-dir", type=Path, default=Path("reports/phase2"))
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    evaluate(config, args.output_dir)


if __name__ == "__main__":
    main()
