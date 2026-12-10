#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
KIND_CLUSTER="${KIND_CLUSTER:-mlops}"
CONTEXT="kind-${KIND_CLUSTER}"
DURATION="${LOAD_TEST_DURATION:-60}"
TARGET_RPS="${LOAD_TEST_RPS:-20}"
WAIT_SECONDS="${LOAD_TEST_WAIT_SECONDS:-$((DURATION + 120))}"

if [[ ! "${DURATION}" =~ ^[1-9][0-9]*$ ]] || (( DURATION > 480 )); then
  echo "LOAD_TEST_DURATION must be an integer from 1 to 480 seconds" >&2
  exit 1
fi

if [[ ! "${TARGET_RPS}" =~ ^[1-9][0-9]*([.][0-9]+)?$ ]]; then
  echo "LOAD_TEST_RPS must be a positive number" >&2
  exit 1
fi

kubectl --context "${CONTEXT}" create configmap titlerouter-load-test-code \
  --namespace titlerouter \
  --from-file=load-test.py="${ROOT_DIR}/scripts/load-test.py" \
  --dry-run=client -o yaml |
  kubectl --context "${CONTEXT}" apply -f -
kubectl --context "${CONTEXT}" create configmap titlerouter-load-test-settings \
  --namespace titlerouter \
  --from-literal=duration="${DURATION}" \
  --from-literal=rps="${TARGET_RPS}" \
  --dry-run=client -o yaml |
  kubectl --context "${CONTEXT}" apply -f -
kubectl --context "${CONTEXT}" delete job titlerouter-load-test \
  --namespace titlerouter --ignore-not-found --wait=true
kubectl --context "${CONTEXT}" apply \
  -f "${ROOT_DIR}/k8s/monitoring/load-test-job.yaml"
kubectl --context "${CONTEXT}" wait --for=condition=complete \
  job/titlerouter-load-test --namespace titlerouter \
  --timeout="${WAIT_SECONDS}s"
kubectl --context "${CONTEXT}" logs job/titlerouter-load-test \
  --namespace titlerouter
