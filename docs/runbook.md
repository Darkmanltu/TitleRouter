# TitleRouter Operations Runbook

These procedures are for the isolated local kind environment. The API,
MLflow, Prometheus, Grafana, and review endpoints are unauthenticated; do not
expose their port-forwards outside the local machine.

## Start and inspect

```bash
./scripts/bootstrap.sh
./scripts/deploy-local.sh
kubectl --context kind-mlops get pods -n titlerouter
kubectl --context kind-mlops rollout status deployment/titlerouter -n titlerouter
```

Port-forward the API and check health:

```bash
./scripts/port-forward-titlerouter.sh
curl http://127.0.0.1:8000/health
```

## Drift report and alert

Install the drift-report dependency in the active virtual environment, then
compare the training reference with the prepared 2026 drift set:

```bash
python -m pip install -r requirements-drift.txt
python -m src.drift.report
```

The report writes an HTML artifact, JSON summary, and Prometheus metric under
`reports/phase3/drift/` (ignored by Git). Publish the summary to the local API
so `/metrics` exposes `titlerouter_drift_share`:

```bash
./scripts/publish-drift-metrics.sh
```

The Evidently CLI disables its telemetry before importing the library; report
inputs remain local.

This is a manual reference-vs-drift-set comparison, not a continuously
collected live-traffic drift estimate. The >30% alert measures drifted feature
share, not a measured model-accuracy drop. Review labeled outcomes before
retraining or changing the champion.

To validate the drift alert, run the controlled synthetic-data demo while the
Prometheus port-forward is active:

```bash
python scripts/demo-drift-alert.py
```

The helper builds an Evidently report from synthetic current data, waits for
`TitleRouterDatasetDrift` to fire, then restores the real prepared-set summary
in the API ConfigMap and verifies its Prometheus value. Only the local report
and firing-state evidence are retained; the synthetic summary is not left
published.

For an in-cluster load test, defaults are 60 seconds at 20 requests per
second. Change them for a controlled HPA exercise without editing the Job:

```bash
LOAD_TEST_DURATION=120 LOAD_TEST_RPS=80 \
  ./scripts/run-load-test-in-cluster.sh
```

Save the JSON output together with the Prometheus query/alert state. After
stress testing, allow the HPA to return to its configured minimum before
measuring pod-loss recovery.

## Latency and scaling

For the resource-constrained, single-node kind cluster, review memory headroom
before adding monitoring components. If approved, install the monitoring stack
and metrics API:

```bash
./scripts/install-monitoring.sh
./scripts/install-metrics-server.sh
kubectl --context kind-mlops apply -f k8s/base/hpa.yaml
```

Port-forward Grafana:

```bash
kubectl --context kind-mlops port-forward -n monitoring \
  svc/monitoring-grafana 3000:80
```

Sign in at <http://127.0.0.1:3000> as `admin`. Retrieve the generated local
password with:

```bash
kubectl --context kind-mlops get secret monitoring-grafana -n monitoring \
  -o jsonpath='{.data.admin-password}' | base64 --decode
```

The dashboard is titled **TitleRouter Overview**.

## Alert validation

Forward Prometheus in a separate terminal:

```bash
kubectl --context kind-mlops port-forward -n monitoring \
  svc/monitoring-kube-prometheus-prometheus 9090:9090
```

Confirm both API targets are up and inspect active alerts:

```bash
curl -s 'http://127.0.0.1:9090/api/v1/targets' |
  python -c 'import json,sys; d=json.load(sys.stdin)["data"]; print([(t["labels"].get("pod"),t["health"],t["lastError"]) for t in d["activeTargets"] if t["labels"].get("job")=="titlerouter"])'
curl -s 'http://127.0.0.1:9090/api/v1/alerts' |
  python -c 'import json,sys; d=json.load(sys.stdin)["data"]["alerts"]; print([(a["labels"].get("alertname"),a["state"],a.get("value")) for a in d if a["labels"].get("alertname","").startswith("TitleRouter")])'
```

The rules require sustained conditions: prediction p95 >100 ms for 2 minutes,
review share >40% for 5 minutes, and drift share >30% for 5 minutes. An alert
in `pending` has not satisfied its `for` duration yet. For a latency alert
smoke test, the local API port-forward may be stressed deliberately:

```bash
python scripts/load-test.py --url http://127.0.0.1:8000 \
  --duration 180 --rps 120
```

This is fault-injection/demo load, not the NFR measurement: port-forward pins
this stress test to one API pod. Use the in-cluster Service test above for NFR
and HPA evidence. Stop the stress test once the alert reaches `firing`.

To demonstrate the review-share alert, keep the API and Prometheus
port-forwards running and use the bounded helper:

```bash
python scripts/demo-review-alert.py --api-url http://127.0.0.1:8000
```

It repeatedly submits the known low-confidence demo title, waits for the
5-minute alert, and deletes only the review IDs it created. It writes the
alert state and cleanup count to
`reports/phase3/evidence/review-share-alert.json`. If interrupted, inspect
the helper's output and remove only its generated rows before continuing.

Run the load generator inside the cluster so requests go through the Service
instead of being pinned to one pod by `kubectl port-forward`:

```bash
./scripts/run-load-test-in-cluster.sh
```

The script prints request count, errors, achieved rate, and p50/p95/max
latency. Keep the output as evidence; do not claim the 100 ms NFR is met unless
the reported p95 is below 100 ms for the 20 rps run. The Job uses the
in-cluster TitleRouter Service and does not rely on port-forward balancing.
With metrics-server available, observe HPA behavior using:

```bash
kubectl --context kind-mlops get hpa -n titlerouter --watch
kubectl --context kind-mlops top pods -n titlerouter
```

## Pod recovery

Measure service continuity with the load generator running inside the cluster.
Use a controlled 2 rps rate for recovery; NFR2 is measured separately at
20 rps. In terminal A:

```bash
LOAD_TEST_DURATION=120 LOAD_TEST_RPS=2 \
  ./scripts/run-load-test-in-cluster.sh
```

Once its Job pod is running, delete one API pod in terminal B and measure
restoration of the Deployment's desired ready replica count:

```bash
POD="$(kubectl --context kind-mlops get pods -n titlerouter \
  -l app=titlerouter -o jsonpath='{.items[0].metadata.name}')"
SECONDS=0
kubectl --context kind-mlops delete pod -n titlerouter "${POD}" --wait=false
while true; do
  READY="$(kubectl --context kind-mlops get deployment titlerouter \
    -n titlerouter -o jsonpath='{.status.readyReplicas}')"
  DESIRED="$(kubectl --context kind-mlops get deployment titlerouter \
    -n titlerouter -o jsonpath='{.spec.replicas}')"
  if [[ "${READY}" =~ ^[0-9]+$ && "${DESIRED}" =~ ^[0-9]+$ ]] &&
    (( READY >= DESIRED )); then
    break
  fi
  if (( SECONDS >= 120 )); then
    echo "replica recovery did not finish within 120 seconds" >&2
    exit 1
  fi
  sleep 1
done
printf 'Ready capacity restored in %s seconds\n' "${SECONDS}"
```

The load Job output records errors and p95 while requests use the Kubernetes
Service. Record the replacement time separately; the NFR target is full
desired-capacity recovery within 60 seconds. A port-forward may remain pinned
to the deleted pod, so do not use it to measure service continuity.

## Model rollback

List registered versions first. Replace `1` below with the known-good version
to restore; never guess a version:

```bash
python -c 'from mlflow import MlflowClient; c=MlflowClient("http://127.0.0.1:5001"); print([(v.version, v.current_stage) for v in c.search_model_versions("name=\u0027titlerouter\u0027")])'
```

With the MLflow port-forward active on port 5001, move the alias and restart
both API pods to reload it:

```bash
python -c 'from mlflow import MlflowClient; MlflowClient("http://127.0.0.1:5001").set_registered_model_alias("titlerouter", "champion", "1")'
kubectl --context kind-mlops rollout restart deployment/titlerouter -n titlerouter
kubectl --context kind-mlops rollout status deployment/titlerouter -n titlerouter
```

## Image rollback

```bash
kubectl --context kind-mlops rollout history deployment/titlerouter -n titlerouter
kubectl --context kind-mlops rollout undo deployment/titlerouter -n titlerouter
kubectl --context kind-mlops rollout status deployment/titlerouter -n titlerouter
```

The existing local rollout history is required; a fresh installation may have
no prior ReplicaSet to restore.
Before undoing, inspect the target revision's image and scan it for critical
vulnerabilities. Do not roll back to an image that has not been validated as a
safe target; the available historical `phase2` image was not used for the
rollback demonstration.

## Security policy verification

The `titlerouter` namespace enforces Kubernetes Pod Security Admission
`restricted`. Confirm the label and verify that a privileged pod is rejected:

```bash
kubectl --context kind-mlops get namespace titlerouter --show-labels
kubectl --context kind-mlops run psp-negative-test -n titlerouter \
  --image=busybox:1.36 --restart=Never \
  --overrides='{"spec":{"containers":[{"name":"test","image":"busybox:1.36","command":["sleep","5"],"securityContext":{"privileged":true}}]}}'
```

The run command should be denied by the API server. If it is unexpectedly
accepted, delete the test pod immediately and investigate the namespace
admission labels.
