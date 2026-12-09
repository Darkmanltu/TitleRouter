import json
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from src.serving.app import create_app


class FakeModel:
    classes_ = np.array(["biology", "physics"])

    def predict_proba(self, titles: list[str]) -> np.ndarray:
        if titles[0] == "clear":
            return np.array([[0.95, 0.05]])
        return np.array([[0.55, 0.45]])


def test_prediction_metrics_and_human_review_flow(tmp_path: Path) -> None:
    app = create_app(
        model_loader=lambda: (FakeModel(), 0.6),
        review_db_path=tmp_path / "reviews.sqlite3",
    )

    with TestClient(app) as client:
        confident = client.post("/predict", json={"title": "  clear  "})
        assert confident.status_code == 200
        assert confident.json() == {
            "label": "biology",
            "confidence": 0.95,
            "review_required": False,
            "review_id": None,
        }

        uncertain = client.post("/predict", json={"title": "ambiguous"})
        assert uncertain.status_code == 200
        review_id = uncertain.json()["review_id"]
        assert uncertain.json()["review_required"] is True
        assert review_id
        assert len(client.get("/review").json()) == 1

        correction = client.post(
            f"/review/{review_id}", json={"corrected_label": "physics"}
        )
        assert correction.status_code == 200
        assert correction.json()["status"] == "completed"
        assert client.get("/review").json() == []
        assert client.post(
            f"/review/{review_id}", json={"corrected_label": "physics"}
        ).status_code == 409
        assert client.post(
            f"/review/{review_id}", json={"corrected_label": "other"}
        ).status_code == 422

        metrics = client.get("/metrics")
        assert metrics.status_code == 200
        assert "titlerouter_low_confidence_predictions_total 1.0" in metrics.text
        assert "titlerouter_predictions_total{label=\"biology\"} 2.0" in metrics.text


def test_health_and_prediction_input_validation(tmp_path: Path) -> None:
    app = create_app(
        model_loader=lambda: (FakeModel(), 0.6),
        review_db_path=tmp_path / "reviews.sqlite3",
    )

    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}
        assert client.post("/predict", json={"title": "  "}).status_code == 422
        assert client.post("/predict", json={"title": "x" * 501}).status_code == 422


def test_metrics_expose_latest_drift_summary(tmp_path: Path) -> None:
    drift_summary = tmp_path / "drift_summary.json"
    app = create_app(
        model_loader=lambda: (FakeModel(), 0.6),
        review_db_path=tmp_path / "reviews.sqlite3",
        drift_summary_path=drift_summary,
    )

    with TestClient(app) as client:
        before_report = client.get("/metrics")
        assert "titlerouter_drift_share NaN" in before_report.text

        drift_summary.write_text(
            json.dumps({"drift_share": 0.375, "alert": True}), encoding="utf-8"
        )
        after_report = client.get("/metrics")
        assert "titlerouter_drift_share 0.375" in after_report.text
        assert "titlerouter_drift_detected 1.0" in after_report.text
