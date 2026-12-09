from __future__ import annotations

import json
import os
import sqlite3
import time
from collections.abc import Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import mlflow
import mlflow.sklearn
import numpy as np
from fastapi import FastAPI, HTTPException, Request
from mlflow import MlflowClient
from mlflow.exceptions import MlflowException
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from pydantic import BaseModel, Field, field_validator
from starlette.responses import Response

from src.serving.review_store import ReviewStore

MODEL_NAME = os.environ.get("MLFLOW_MODEL_NAME", "titlerouter")


def load_champion() -> tuple[Any, float]:
    tracking_uri = os.environ.get(
        "MLFLOW_TRACKING_URI", "http://mlflow.mlflow.svc.cluster.local:5000"
    )
    mlflow.set_tracking_uri(tracking_uri)
    client = MlflowClient(tracking_uri=tracking_uri)
    try:
        version = client.get_model_version_by_alias(MODEL_NAME, "champion")
    except MlflowException as error:
        raise RuntimeError(
            f"Unable to load champion alias for registered model {MODEL_NAME!r}"
        ) from error
    try:
        threshold = float(version.tags["review_threshold"])
    except (KeyError, ValueError) as error:
        raise RuntimeError(
            f"Model {MODEL_NAME!r} champion has no valid review_threshold tag"
        ) from error
    if not np.isfinite(threshold) or not 0 <= threshold <= 1:
        raise RuntimeError("Champion review_threshold must be a probability")
    model = mlflow.sklearn.load_model(f"models:/{MODEL_NAME}@champion")
    return model, threshold


class PredictionRequest(BaseModel):
    title: str = Field(min_length=1, max_length=500)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        title = value.strip()
        if not title:
            raise ValueError("title must not be blank")
        return title


class PredictionResponse(BaseModel):
    label: str
    confidence: float
    review_required: bool
    review_id: str | None = None


class ReviewCorrection(BaseModel):
    corrected_label: str = Field(min_length=1)

    @field_validator("corrected_label")
    @classmethod
    def normalize_label(cls, value: str) -> str:
        label = value.strip()
        if not label:
            raise ValueError("corrected_label must not be blank")
        return label


class ReviewItem(BaseModel):
    review_id: str
    title: str
    predicted_label: str
    confidence: float
    review_threshold: float
    created_at: str


def create_app(
    model_loader: Callable[[], tuple[Any, float]] = load_champion,
    review_db_path: Path | None = None,
    drift_summary_path: Path | None = None,
) -> FastAPI:
    registry = CollectorRegistry()
    request_count = Counter(
        "titlerouter_http_requests",
        "HTTP requests by method, route, and response status",
        ["method", "route", "status"],
        registry=registry,
    )
    error_count = Counter(
        "titlerouter_http_errors",
        "HTTP requests returning an error status",
        ["method", "route", "status"],
        registry=registry,
    )
    request_latency = Histogram(
        "titlerouter_http_request_duration_seconds",
        "HTTP request latency in seconds",
        ["method", "route"],
        registry=registry,
    )
    low_confidence_count = Counter(
        "titlerouter_low_confidence_predictions",
        "Predictions routed to human review",
        registry=registry,
    )
    predicted_class_count = Counter(
        "titlerouter_predictions",
        "Predictions by predicted class",
        ["label"],
        registry=registry,
    )
    drift_share = Gauge(
        "titlerouter_drift_share",
        "Share of monitored features reported as drifted",
        registry=registry,
    )
    drift_detected = Gauge(
        "titlerouter_drift_detected",
        "Whether the latest Evidently report exceeded its drift threshold",
        registry=registry,
    )
    drift_share.set(float("nan"))
    drift_detected.set(float("nan"))
    database_path = review_db_path or Path(
        os.environ.get("REVIEW_DB_PATH", "data/reviews.sqlite3")
    )
    drift_path = drift_summary_path or Path(
        os.environ.get(
            "DRIFT_SUMMARY_PATH",
            "/var/run/titlerouter-drift/drift_summary.json",
        )
    )
    store = ReviewStore(database_path)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        model, threshold = model_loader()
        if not hasattr(model, "classes_") or not hasattr(model, "predict_proba"):
            raise RuntimeError("Champion model must expose classes_ and predict_proba")
        store.initialize()
        app.state.model = model
        app.state.review_threshold = threshold
        app.state.labels = {str(label) for label in model.classes_}
        app.state.review_store = store
        yield

    app = FastAPI(title="TitleRouter API", version="0.2.0", lifespan=lifespan)
    app.state.prometheus_registry = registry

    @app.middleware("http")
    async def observe_requests(request: Request, call_next):
        started = time.perf_counter()
        status = 500
        route = "unmatched"
        try:
            response = await call_next(request)
            status = response.status_code
            route_object = request.scope.get("route")
            route = getattr(route_object, "path", route)
            return response
        finally:
            request_count.labels(request.method, route, str(status)).inc()
            request_latency.labels(request.method, route).observe(
                time.perf_counter() - started
            )
            if status >= 400:
                error_count.labels(request.method, route, str(status)).inc()

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/metrics")
    def metrics() -> Response:
        if drift_path.is_file():
            summary = json.loads(drift_path.read_text(encoding="utf-8"))
            share = float(summary["drift_share"])
            alert = bool(summary["alert"])
            if not np.isfinite(share) or not 0 <= share <= 1:
                raise ValueError("Drift summary share must be a probability")
            drift_share.set(share)
            drift_detected.set(float(alert))
        else:
            drift_share.set(float("nan"))
            drift_detected.set(float("nan"))
        return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)

    @app.post("/predict", response_model=PredictionResponse)
    def predict(payload: PredictionRequest, request: Request) -> PredictionResponse:
        model = request.app.state.model
        probabilities = np.asarray(model.predict_proba([payload.title])[0], dtype=float)
        if (
            probabilities.ndim != 1
            or probabilities.size != len(model.classes_)
            or not np.isfinite(probabilities).all()
            or (probabilities < 0).any()
            or probabilities.sum() <= 0
        ):
            raise RuntimeError("Champion model returned invalid class probabilities")
        class_index = int(np.argmax(probabilities))
        label = str(model.classes_[class_index])
        confidence = float(probabilities[class_index])
        threshold = float(request.app.state.review_threshold)
        review_required = confidence < threshold
        review_id = None
        predicted_class_count.labels(label).inc()
        if review_required:
            low_confidence_count.inc()
            review_id = request.app.state.review_store.enqueue(
                payload.title, label, confidence, threshold
            )
        return PredictionResponse(
            label=label,
            confidence=confidence,
            review_required=review_required,
            review_id=review_id,
        )

    @app.get("/review", response_model=list[ReviewItem])
    def pending_reviews(request: Request) -> list[dict[str, Any]]:
        return request.app.state.review_store.pending()

    @app.post("/review/{review_id}")
    def submit_review(
        review_id: str,
        correction: ReviewCorrection,
        request: Request,
    ) -> dict[str, str]:
        if correction.corrected_label not in request.app.state.labels:
            raise HTTPException(
                status_code=422,
                detail="corrected_label must match a configured model label",
            )
        try:
            result = request.app.state.review_store.correct(
                review_id, correction.corrected_label
            )
        except sqlite3.Error as error:
            raise HTTPException(
                status_code=503, detail="Review store is unavailable"
            ) from error
        if result == "not_found":
            raise HTTPException(status_code=404, detail="Review item not found")
        if result == "already_reviewed":
            raise HTTPException(status_code=409, detail="Review item already completed")
        return {"review_id": review_id, "status": result}

    return app


app = create_app()
