#!/usr/bin/env bash
set -euo pipefail

export PATH="${HOME}/.local/bin:${PATH}"

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
KIND_CLUSTER="${KIND_CLUSTER:-mlops}"
CHART_VERSION="94.6.0"
CONTEXT="kind-${KIND_CLUSTER}"

if ! command -v helm >/dev/null 2>&1 || ! command -v kubectl >/dev/null 2>&1; then
  echo "helm and kubectl are required to install monitoring" >&2
  exit 1
fi

if ! kind get clusters | grep -Fxq "${KIND_CLUSTER}"; then
  echo "kind cluster '${KIND_CLUSTER}' does not exist" >&2
  exit 1
fi

helm repo add prometheus-community \
  https://prometheus-community.github.io/helm-charts
helm repo update prometheus-community
helm upgrade --install monitoring \
  prometheus-community/kube-prometheus-stack \
  --version "${CHART_VERSION}" \
  --kube-context "${CONTEXT}" \
  --namespace monitoring \
  --create-namespace \
  --values "${ROOT_DIR}/k8s/monitoring/values.yaml" \
  --wait --timeout 15m
kubectl --context "${CONTEXT}" apply \
  -f "${ROOT_DIR}/k8s/monitoring/titlerouter-servicemonitor.yaml" \
  -f "${ROOT_DIR}/k8s/monitoring/titlerouter-alerts.yaml" \
  -f "${ROOT_DIR}/k8s/monitoring/titlerouter-dashboard.yaml"
