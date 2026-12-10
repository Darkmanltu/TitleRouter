#!/usr/bin/env bash
set -euo pipefail

KIND_CLUSTER="${KIND_CLUSTER:-mlops}"
REPORT="${1:-reports/phase3/drift/drift_summary.json}"

if [[ ! -s "${REPORT}" ]]; then
  echo "drift summary not found or empty: ${REPORT}" >&2
  exit 1
fi

kubectl --context "kind-${KIND_CLUSTER}" create configmap titlerouter-drift \
  --namespace titlerouter \
  --from-file=drift_summary.json="${REPORT}" \
  --dry-run=client -o yaml |
  kubectl --context "kind-${KIND_CLUSTER}" apply -f -
