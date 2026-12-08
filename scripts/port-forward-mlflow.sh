#!/usr/bin/env bash
set -euo pipefail

kubectl port-forward -n mlflow service/mlflow 5001:5000
