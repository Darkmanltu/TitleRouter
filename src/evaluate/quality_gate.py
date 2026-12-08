from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import yaml


def check_quality_gate(metrics: dict[str, Any], minimum_macro_f1: float) -> None:
    actual = float(metrics["test"]["macro_f1"])
    if actual < minimum_macro_f1:
        raise ValueError(
            f"Test macro-F1 {actual:.4f} is below the required "
            f"minimum {minimum_macro_f1:.4f}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Enforce the model quality gate")
    parser.add_argument("--config", type=Path, default=Path("params.yaml"))
    parser.add_argument(
        "--metrics", type=Path, default=Path("reports/phase2/evaluation.json")
    )
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    metrics = json.loads(args.metrics.read_text(encoding="utf-8"))
    minimum = float(config["evaluate"]["quality_gate"]["min_macro_f1"])
    check_quality_gate(metrics, minimum)
    print(
        f"Quality gate passed: test macro-F1 {metrics['test']['macro_f1']:.4f} "
        f">= {minimum:.4f}"
    )


if __name__ == "__main__":
    main()
