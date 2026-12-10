from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("evidently")

from src.drift.report import build_drift_report


def test_drift_report_writes_evidence_and_metrics(tmp_path: Path) -> None:
    labels = ["mathematics", "computer_science", "economics", "physics"]
    reference = pd.DataFrame(
        {
            "title": [
                f"Study {index} of numerical methods and domain {index % 4}"
                for index in range(80)
            ],
            "label": [labels[index % len(labels)] for index in range(80)],
        }
    )
    current = pd.DataFrame(
        {
            "title": [
                f"{'!' * (index % 10 + 1)} {str(index % 10) * (index % 12 + 8)} "
                f"{'alpha ' * (index % 4 + 1)}"
                for index in range(80)
            ],
            "label": ["physics"] * 80,
        }
    )
    reference_path = tmp_path / "reference.csv"
    current_path = tmp_path / "current.csv"
    reference.to_csv(reference_path, index=False)
    current.to_csv(current_path, index=False)

    result = build_drift_report(
        reference_path, current_path, tmp_path / "evidence", drift_share_threshold=0.1
    )

    assert result["total_columns"] > 0
    assert result["drift_share"] > 0
    assert result["alert"] is True
    assert (tmp_path / "evidence" / "drift_report.html").is_file()
    metrics = (tmp_path / "evidence" / "drift_metrics.prom").read_text()
    assert "titlerouter_drift_share " in metrics
    assert "titlerouter_drift_detected 1" in metrics


def test_drift_report_rejects_missing_columns(tmp_path: Path) -> None:
    bad = tmp_path / "bad.csv"
    pd.DataFrame({"title": ["Missing a label"]}).to_csv(bad, index=False)
    valid = tmp_path / "valid.csv"
    pd.DataFrame({"title": ["Valid title"], "label": ["physics"]}).to_csv(
        valid, index=False
    )

    with pytest.raises(ValueError, match="label columns"):
        build_drift_report(bad, valid, tmp_path / "evidence")
