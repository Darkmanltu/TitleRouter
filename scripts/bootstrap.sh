#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
KIND_CLUSTER="${KIND_CLUSTER:-mlops}"
KIND_CONFIG="${ROOT_DIR}/k8s/kind-config.yaml"

if ! command -v kind >/dev/null 2>&1 || ! command -v kubectl >/dev/null 2>&1; then
  echo "kind and kubectl are required" >&2
  exit 1
fi

if ! kind get clusters | grep -Fxq "${KIND_CLUSTER}"; then
  kind create cluster --config "${KIND_CONFIG}"
fi

kubectl cluster-info --context "kind-${KIND_CLUSTER}" >/dev/null
kubectl apply -f "${ROOT_DIR}/k8s/mlflow/namespace.yaml"
kubectl apply -f "${ROOT_DIR}/k8s/mlflow/deployment.yaml"
kubectl rollout status deployment/mlflow -n mlflow --timeout=300s
kubectl get service mlflow -n mlflow
