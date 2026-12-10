#!/usr/bin/env bash
set -euo pipefail

KIND_CLUSTER="${KIND_CLUSTER:-mlops}"
VERSION="v0.7.2"
CONTEXT="kind-${KIND_CLUSTER}"

if ! command -v kubectl >/dev/null 2>&1 || ! command -v kind >/dev/null 2>&1; then
  echo "kubectl and kind are required" >&2
  exit 1
fi

if ! kind get clusters | grep -Fxq "${KIND_CLUSTER}"; then
  echo "kind cluster '${KIND_CLUSTER}' does not exist" >&2
  exit 1
fi

kubectl --context "${CONTEXT}" apply -f \
  "https://github.com/kubernetes-sigs/metrics-server/releases/download/${VERSION}/components.yaml"
kubectl --context "${CONTEXT}" patch deployment metrics-server \
  --namespace kube-system \
  --type=json \
  --patch='[{"op":"replace","path":"/spec/template/spec/containers/0/args","value":["--cert-dir=/tmp","--secure-port=10250","--kubelet-preferred-address-types=InternalIP,ExternalIP,Hostname","--kubelet-use-node-status-port","--metric-resolution=15s","--kubelet-insecure-tls"]}]'
kubectl --context "${CONTEXT}" rollout status deployment/metrics-server \
  --namespace kube-system --timeout=180s
kubectl --context "${CONTEXT}" top nodes
