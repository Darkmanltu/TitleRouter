from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

import joblib
import mlflow
import mlflow.sklearn
import pandas as pd
import yaml
from mlflow import MlflowClient
from sklearn.metrics import f1_score
from sklearn.model_selection import train_test_split

from src.train.model import build_pipeline


def _as_mlflow_value(value: Any) -> str | float | int | bool:
    if value is None:
        return "none"
    if isinstance(value, (str, float, int, bool)):
        return value
    return json.dumps(value, sort_keys=True)


def train(config: dict[str, Any], output_dir: Path) -> dict[str, Any]:
    settings = config["train"]
    prepare_settings = config["prepare"]
    labels = [str(label) for label in prepare_settings["allowed_labels"]]
    train_frame = pd.read_csv(settings.get("train_data", "data/processed/train.csv"))
    if not {"title", "label"}.issubset(train_frame.columns):
        raise ValueError("Training data must include title and label columns")
    if set(train_frame["label"]) != set(labels):
        raise ValueError("Training data labels do not match prepare.allowed_labels")

    seed = int(settings["seed"])
    fit_frame, tune_frame = train_test_split(
        train_frame,
        test_size=float(settings["tuning_validation_size"]),
        random_state=seed,
        stratify=train_frame["label"],
    )
    tracking_uri = os.environ.get(
        "MLFLOW_TRACKING_URI", str(settings["tracking_uri"])
    )
    mlflow.set_tracking_uri(tracking_uri)
    mlflow.set_experiment(str(settings["experiment_name"]))
    client = MlflowClient(tracking_uri=tracking_uri)
    candidates = settings["candidates"]
    if not candidates:
        raise ValueError("train.candidates must contain at least one candidate")

    output_dir.mkdir(parents=True, exist_ok=True)
    with mlflow.start_run(run_name="tfidf-logistic-regression") as parent_run:
        mlflow.set_tags(
            {
                "model_family": "tfidf-logistic-regression",
                "phase": "phase-2",
                "dataset": str(prepare_settings["source"]["dataset_id"]),
            }
        )
        mlflow.log_params(
            {
                "seed": seed,
                "training_rows": len(train_frame),
                "tuning_rows": len(tune_frame),
                "candidate_count": len(candidates),
            }
        )

        best_score = -1.0
        best_parameters: dict[str, Any] | None = None
        for index, parameters in enumerate(candidates):
            with mlflow.start_run(
                run_name=f"candidate-{index + 1:02d}", nested=True
            ):
                mlflow.log_params(
                    {
                        key: _as_mlflow_value(value)
                        for key, value in parameters.items()
                    }
                )
                candidate = build_pipeline(parameters, seed)
                candidate.fit(fit_frame["title"], fit_frame["label"])
                prediction = candidate.predict(tune_frame["title"])
                score = float(
                    f1_score(
                        tune_frame["label"],
                        prediction,
                        labels=labels,
                        average="macro",
                    )
                )
                mlflow.log_metric("tuning_macro_f1", score)
                if score > best_score:
                    best_score = score
                    best_parameters = dict(parameters)

        if best_parameters is None:
            raise RuntimeError("No training candidate completed successfully")

        final_model = build_pipeline(best_parameters, seed)
        final_model.fit(train_frame["title"], train_frame["label"])
        model_name = str(settings["registered_model_name"])
        model_info = mlflow.sklearn.log_model(
            final_model,
            name="model",
            registered_model_name=model_name,
            metadata={"labels": labels, "review_threshold": "not-calibrated"},
        )
        versions = client.search_model_versions(f"name='{model_name}'")
        version = next(
            (
                model_version
                for model_version in versions
                if model_version.run_id == parent_run.info.run_id
            ),
            None,
        )
        if version is None:
            raise RuntimeError(
                f"MLflow did not register a model version for run "
                f"{parent_run.info.run_id}"
            )
        mlflow.log_params(
            {f"selected_{key}": _as_mlflow_value(value) for key, value in best_parameters.items()}
        )
        mlflow.log_metric("tuning_macro_f1", best_score)
        mlflow.log_metric("final_training_rows", len(train_frame))
        joblib.dump(final_model, output_dir / "model.joblib")
        metadata = {
            "model_name": model_name,
            "model_version": str(version.version),
            "run_id": parent_run.info.run_id,
            "model_uri": model_info.model_uri,
            "tracking_uri": tracking_uri,
            "labels": labels,
            "parameters": best_parameters,
            "tuning_macro_f1": best_score,
        }
        (output_dir / "run.json").write_text(
            json.dumps(metadata, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    print(
        f"Registered {metadata['model_name']} version {metadata['model_version']} "
        f"with tuning macro-F1 {best_score:.4f}"
    )
    return metadata


def main() -> None:
    parser = argparse.ArgumentParser(description="Train the TitleRouter baseline")
    parser.add_argument("--config", type=Path, default=Path("params.yaml"))
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    train(
        config,
        Path(config["train"].get("output_dir", "data/models")),
    )


if __name__ == "__main__":
    main()
