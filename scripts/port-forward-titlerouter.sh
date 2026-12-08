#!/usr/bin/env bash
set -euo pipefail

KIND_CLUSTER="${KIND_CLUSTER:-mlops}"
kubectl --context "kind-${KIND_CLUSTER}" \
  port-forward --namespace titlerouter service/titlerouter 8000:8000
