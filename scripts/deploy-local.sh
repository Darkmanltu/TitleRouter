#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
KIND_CLUSTER="${KIND_CLUSTER:-mlops}"
IMAGE="${TITLEROUTER_IMAGE:-titlerouter:phase2}"
CONTEXT="kind-${KIND_CLUSTER}"

if ! command -v docker >/dev/null 2>&1 || ! command -v kind >/dev/null 2>&1; then
  echo "docker and kind are required for local deployment" >&2
  exit 1
fi

if ! kind get clusters | grep -Fxq "${KIND_CLUSTER}"; then
  echo "kind cluster '${KIND_CLUSTER}' does not exist; run scripts/bootstrap.sh first" >&2
  exit 1
fi

docker build --file "${ROOT_DIR}/Dockerfile" --tag "${IMAGE}" "${ROOT_DIR}"
kind load docker-image "${IMAGE}" --name "${KIND_CLUSTER}"
kubectl --context "${CONTEXT}" apply -f "${ROOT_DIR}/k8s/base/titlerouter.yaml"
kubectl --context "${CONTEXT}" rollout restart deployment/titlerouter \
  --namespace titlerouter
kubectl --context "${CONTEXT}" rollout status deployment/titlerouter \
  --namespace titlerouter --timeout=300s
kubectl --context "${CONTEXT}" get pods --namespace titlerouter
