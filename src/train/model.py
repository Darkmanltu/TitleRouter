from __future__ import annotations

from typing import Any

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, f1_score
from sklearn.pipeline import Pipeline


def build_pipeline(parameters: dict[str, Any], seed: int) -> Pipeline:
    vectorizer = TfidfVectorizer(
        ngram_range=tuple(parameters["ngram_range"]),
        min_df=int(parameters.get("min_df", 1)),
        max_features=int(parameters.get("max_features", 50_000)),
        sublinear_tf=True,
        strip_accents="unicode",
    )
    classifier = LogisticRegression(
        C=float(parameters["C"]),
        class_weight=parameters["class_weight"],
        max_iter=int(parameters.get("max_iter", 1_000)),
        random_state=seed,
    )
    return Pipeline([("tfidf", vectorizer), ("classifier", classifier)])


def classification_metrics(
    truth: list[str] | np.ndarray,
    prediction: list[str] | np.ndarray,
    labels: list[str],
) -> dict[str, Any]:
    report = classification_report(
        truth,
        prediction,
        labels=labels,
        output_dict=True,
        zero_division=0,
    )
    return {
        "accuracy": float(accuracy_score(truth, prediction)),
        "macro_f1": float(f1_score(truth, prediction, labels=labels, average="macro")),
        "weighted_f1": float(
            f1_score(truth, prediction, labels=labels, average="weighted")
        ),
        "per_class": {
            label: {
                "precision": float(report[label]["precision"]),
                "recall": float(report[label]["recall"]),
                "f1": float(report[label]["f1-score"]),
                "support": int(report[label]["support"]),
            }
            for label in labels
        },
    }


def select_review_threshold(
    truth: list[str] | np.ndarray,
    prediction: list[str] | np.ndarray,
    confidence: np.ndarray,
    max_review_rate: float,
) -> dict[str, float]:
    if not 0 <= max_review_rate < 1:
        raise ValueError("max_review_rate must be in [0, 1)")
    truth_array = np.asarray(truth)
    prediction_array = np.asarray(prediction)
    confidence_array = np.asarray(confidence, dtype=float)
    if (
        truth_array.shape != prediction_array.shape
        or truth_array.shape != confidence_array.shape
        or confidence_array.ndim != 1
        or confidence_array.size == 0
    ):
        raise ValueError("truth, prediction, and confidence must be non-empty 1D arrays")
    if not np.isfinite(confidence_array).all() or (
        (confidence_array < 0) | (confidence_array > 1)
    ).any():
        raise ValueError("confidence values must be finite probabilities")

    candidates = np.unique(np.concatenate(([0.0], confidence_array)))
    feasible = [
        threshold
        for threshold in candidates
        if np.mean(confidence_array < threshold) <= max_review_rate
    ]
    threshold = float(max(feasible))
    reviewed = confidence_array < threshold
    accepted = ~reviewed
    accepted_error_rate = (
        float(np.mean(prediction_array[accepted] != truth_array[accepted]))
        if accepted.any()
        else 0.0
    )
    return {
        "threshold": threshold,
        "review_rate": float(np.mean(reviewed)),
        "accepted_error_rate": accepted_error_rate,
    }


def reliability_bins(
    truth: list[str] | np.ndarray,
    prediction: list[str] | np.ndarray,
    confidence: np.ndarray,
    bin_count: int = 10,
) -> tuple[float, list[dict[str, float | int]]]:
    truth_array = np.asarray(truth)
    prediction_array = np.asarray(prediction)
    confidence_array = np.asarray(confidence, dtype=float)
    if (
        truth_array.shape != prediction_array.shape
        or truth_array.shape != confidence_array.shape
        or confidence_array.ndim != 1
        or confidence_array.size == 0
    ):
        raise ValueError("truth, prediction, and confidence must be non-empty 1D arrays")
    if bin_count < 1:
        raise ValueError("bin_count must be positive")

    correctness = prediction_array == truth_array
    bins: list[dict[str, float | int]] = []
    weighted_gap = 0.0
    for index in range(bin_count):
        lower = index / bin_count
        upper = (index + 1) / bin_count
        mask = (confidence_array >= lower) & (confidence_array < upper)
        if index == bin_count - 1:
            mask |= confidence_array == 1.0
        if not mask.any():
            continue
        mean_confidence = float(np.mean(confidence_array[mask]))
        accuracy = float(np.mean(correctness[mask]))
        count = int(mask.sum())
        weighted_gap += count / len(confidence_array) * abs(
            mean_confidence - accuracy
        )
        bins.append(
            {
                "lower": lower,
                "upper": upper,
                "mean_confidence": mean_confidence,
                "accuracy": accuracy,
                "count": count,
            }
        )
    return float(weighted_gap), bins
