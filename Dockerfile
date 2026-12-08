FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HOME=/tmp \
    MLFLOW_TRACKING_URI=http://mlflow.mlflow.svc.cluster.local:5000 \
    REVIEW_DB_PATH=/var/lib/titlerouter/reviews.sqlite3

WORKDIR /app

COPY requirements-serving.txt .
RUN python -m pip install --no-cache-dir -r requirements-serving.txt

COPY src ./src

USER 10001:10001
EXPOSE 8000

CMD ["uvicorn", "src.serving.app:app", "--host", "0.0.0.0", "--port", "8000"]
