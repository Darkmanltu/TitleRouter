import numpy as np
import pytest
from sklearn.metrics import f1_score

from src.evaluate.quality_gate import check_quality_gate
from src.train.model import (
    build_pipeline,
    reliability_bins,
    select_review_threshold,
)


def test_tfidf_logistic_regression_learns_distinct_title_domains() -> None:
    training_titles = [
        "quantum particle physics",
        "particle physics quantum",
        "computer software algorithm",
        "software algorithm computer",
    ]
    training_labels = [
        "physics",
        "physics",
        "computer_science",
        "computer_science",
    ]
    model = build_pipeline(
        {
            "ngram_range": [1, 2],
            "C": 2.0,
            "class_weight": None,
            "max_features": 1000,
            "max_iter": 1000,
        },
        seed=42,
    )

    model.fit(training_titles, training_labels)
    predictions = model.predict(
        ["quantum particle", "software algorithm"]
    )

    assert f1_score(
        ["physics", "computer_science"],
        predictions,
        average="macro",
    ) == 1.0


def test_review_threshold_obeys_max_review_rate_and_calculates_selective_error() -> None:
    result = select_review_threshold(
        truth=["physics", "biology", "physics", "biology"],
        prediction=["physics", "biology", "biology", "biology"],
        confidence=np.array([0.95, 0.85, 0.55, 0.30]),
        max_review_rate=0.25,
    )

    assert result["threshold"] == 0.55
    assert result["review_rate"] == 0.25
    assert result["accepted_error_rate"] == 1 / 3


def test_reliability_bins_report_expected_calibration_error() -> None:
    error, bins = reliability_bins(
        truth=["a", "a"],
        prediction=["a", "b"],
        confidence=np.array([0.9, 0.6]),
        bin_count=10,
    )

    assert error == pytest.approx(0.35)
    assert len(bins) == 2


def test_quality_gate_accepts_only_metrics_at_or_above_minimum() -> None:
    check_quality_gate({"test": {"macro_f1": 0.6}}, minimum_macro_f1=0.6)

    with pytest.raises(ValueError, match="below the required minimum"):
        check_quality_gate({"test": {"macro_f1": 0.59}}, minimum_macro_f1=0.6)
