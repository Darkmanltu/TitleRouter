from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

import pandas as pd
import yaml


def _title_features(frame: pd.DataFrame) -> pd.DataFrame:
    titles = frame["title"].fillna("").astype(str).str.strip()
    tokens = titles.str.findall(r"\b[\w'-]+\b")
    return pd.DataFrame(
        {
            "character_count": titles.str.len(),
            "word_count": tokens.str.len(),
            "mean_token_length": tokens.map(
                lambda words: sum(map(len, words)) / max(len(words), 1)
            ),
            "unique_token_ratio": tokens.map(
                lambda words: len({word.lower() for word in words})
                / max(len(words), 1)
            ),
            "digit_ratio": titles.map(
                lambda title: sum(character.isdigit() for character in title)
                / max(len(title), 1)
            ),
            "punctuation_ratio": titles.map(
                lambda title: sum(
                    not character.isalnum() and not character.isspace()
                    for character in title
                )
                / max(len(title), 1)
            ),
            "label": frame["label"].astype(str).to_numpy(),
        }
    )


def _drift_summary(
    snapshot: Any, total_columns: int, drift_share_threshold: float
) -> dict[str, Any]:
    serialized = snapshot.dict()
    metrics = serialized.get("metrics", [])
    for metric in metrics:
        name = metric.get("metric_name", metric.get("metric"))
        result = metric.get("value", metric.get("result", {}))
        if name and name.startswith("DriftedColumnsCount"):
            drifted_columns = int(result["count"])
            share = float(
                result.get(
                    "share",
                    drifted_columns / max(total_columns, 1),
                )
            )
            return {
                "dataset_drift": share > drift_share_threshold,
                "drifted_columns": drifted_columns,
                "total_columns": total_columns,
                "drift_share": share,
            }
        if name != "DatasetDriftMetric":
            continue
        if "share_of_drifted_columns" in result:
            share = float(result["share_of_drifted_columns"])
        elif result.get("number_of_columns"):
            share = float(result["number_of_drifted_columns"]) / float(
                result["number_of_columns"]
            )
        else:
            raise ValueError("Evidently dataset drift metric is missing column counts")
        return {
            "dataset_drift": bool(result["dataset_drift"]),
            "drifted_columns": int(result["number_of_drifted_columns"]),
            "total_columns": int(result["number_of_columns"]),
            "drift_share": share,
        }
    raise ValueError("Evidently report did not include DatasetDriftMetric")


def build_drift_report(
    reference_path: Path,
    current_path: Path,
    output_dir: Path,
    drift_share_threshold: float = 0.3,
) -> dict[str, Any]:
    reference = pd.read_csv(reference_path)
    current = pd.read_csv(current_path)
    for name, frame in (("reference", reference), ("current", current)):
        if not {"title", "label"}.issubset(frame.columns):
            raise ValueError(f"{name} data must include title and label columns")
        if frame.empty:
            raise ValueError(f"{name} data must not be empty")

    reference_features = _title_features(reference)
    current_features = _title_features(current)
    os.environ["DO_NOT_TRACK"] = "1"
    from evidently import Report
    from evidently.presets import DataDriftPreset

    snapshot = Report(metrics=[DataDriftPreset()]).run(
        reference_data=reference_features,
        current_data=current_features,
    )
    summary = _drift_summary(
        snapshot, len(reference_features.columns), drift_share_threshold
    )
    summary.update(
        {
            "reference_rows": len(reference_features),
            "current_rows": len(current_features),
            "threshold": float(drift_share_threshold),
            "alert": summary["drift_share"] > drift_share_threshold,
        }
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    snapshot.save_html(str(output_dir / "drift_report.html"))
    (output_dir / "drift_summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    (output_dir / "drift_metrics.prom").write_text(
        "# HELP titlerouter_drift_share Share of monitored features reported as drifted.\n"
        "# TYPE titlerouter_drift_share gauge\n"
        f"titlerouter_drift_share {summary['drift_share']:.8f}\n"
        "# HELP titlerouter_drift_detected Whether the configured drift threshold was exceeded.\n"
        "# TYPE titlerouter_drift_detected gauge\n"
        f"titlerouter_drift_detected {int(summary['alert'])}\n",
        encoding="utf-8",
    )
    print(
        f"Drift share {summary['drift_share']:.3f} "
        f"({summary['drifted_columns']}/{summary['total_columns']} features); "
        f"alert {'fired' if summary['alert'] else 'not fired'}"
    )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Compare reference titles with a current/drift title sample"
    )
    parser.add_argument("--config", type=Path, default=Path("params.yaml"))
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--current", type=Path)
    parser.add_argument("--output-dir", type=Path, default=Path("reports/phase3/drift"))
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    build_drift_report(
        args.reference or Path("data/processed/train.csv"),
        args.current or Path("data/processed/drift_set.csv"),
        args.output_dir,
        float(config.get("monitoring", {}).get("drift_share_threshold", 0.3)),
    )


if __name__ == "__main__":
    main()
