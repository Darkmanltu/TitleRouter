from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]

ALERT_NAME = "TitleRouterDatasetDrift"
ACTUAL_SUMMARY = ROOT / "reports" / "phase3" / "drift" / "drift_summary.json"
SYNTHETIC_REPORT_DIR = ROOT / "reports" / "phase3" / "drift-alert-demo"
EVIDENCE_PATH = ROOT / "reports" / "phase3" / "evidence" / "drift-alert.json"


def _request_json(url: str) -> dict:
    request = Request(url, method="GET")
    with urlopen(request, timeout=10) as response:
        return json.load(response)


def _alert_state(prometheus_url: str) -> str:
    result = _request_json(f"{prometheus_url.rstrip('/')}/api/v1/alerts")
    for alert in result["data"]["alerts"]:
        if alert.get("labels", {}).get("alertname") == ALERT_NAME:
            return alert["state"]
    return "inactive"


def _publish(context: str, summary_path: Path | None = None) -> None:
    command = ["bash", "scripts/publish-drift-metrics.sh"]
    if summary_path is not None:
        command.append(str(summary_path))
    environment = os.environ.copy()
    environment["KIND_CLUSTER"] = context.removeprefix("kind-")
    subprocess.run(command, cwd=ROOT, env=environment, check=True)


def _published_share(prometheus_url: str) -> float | None:
    query = urlencode({"query": "titlerouter_drift_share"})
    result = _request_json(f"{prometheus_url.rstrip('/')}/api/v1/query?{query}")
    values = result["data"]["result"]
    if not values:
        return None
    return max(float(value["value"][1]) for value in values)


def _synthetic_current_data(path: Path) -> None:
    frame = pd.DataFrame(
        {
            "title": [
                f"!!! {str(index % 10) * (24 + index % 20)} "
                f"{'OUTLIER ' * (index % 5 + 1)}"
                for index in range(160)
            ],
            "label": [
                "out_of_domain" if index % 2 else "biology" for index in range(160)
            ],
        }
    )
    frame.to_csv(path, index=False)


def run_demo(
    prometheus_url: str,
    context: str,
    timeout_seconds: int,
    poll_interval: int,
) -> dict[str, str | float | int | bool]:
    with tempfile.TemporaryDirectory(prefix="titlerouter-drift-alert-") as tmp_dir:
        synthetic_data = Path(tmp_dir) / "current.csv"
        _synthetic_current_data(synthetic_data)
        subprocess.run(
            [
                sys.executable,
                "-m",
                "src.drift.report",
                "--reference",
                str(ROOT / "data" / "processed" / "train.csv"),
                "--current",
                str(synthetic_data),
                "--output-dir",
                str(SYNTHETIC_REPORT_DIR),
            ],
            cwd=ROOT,
            check=True,
        )
    summary = json.loads(
        (SYNTHETIC_REPORT_DIR / "drift_summary.json").read_text(encoding="utf-8")
    )
    if not summary["alert"]:
        raise RuntimeError(
            "Synthetic Evidently sample did not exceed the configured drift threshold"
        )

    actual_summary = json.loads(ACTUAL_SUMMARY.read_text(encoding="utf-8"))
    expected_share = float(actual_summary["drift_share"])
    started_at = datetime.now(UTC).isoformat()
    alert_state = "inactive"
    restored_share: float | None = None
    try:
        _publish(context, SYNTHETIC_REPORT_DIR / "drift_summary.json")
        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            alert_state = _alert_state(prometheus_url)
            print(
                f"drift_share={summary['drift_share']:.3f} alert={alert_state}",
                flush=True,
            )
            if alert_state == "firing":
                break
            time.sleep(poll_interval)
    finally:
        _publish(context)

    restore_deadline = time.monotonic() + 90
    while time.monotonic() < restore_deadline:
        restored_share = _published_share(prometheus_url)
        if restored_share is not None and abs(restored_share - expected_share) < 0.001:
            break
        time.sleep(poll_interval)
    if restored_share is None or abs(restored_share - expected_share) >= 0.001:
        raise RuntimeError("The original drift summary was not restored in Prometheus")
    if alert_state != "firing":
        raise RuntimeError(
            f"{ALERT_NAME} did not reach firing within {timeout_seconds} seconds"
        )

    return {
        "alert": ALERT_NAME,
        "state": alert_state,
        "synthetic_drift_share": float(summary["drift_share"]),
        "threshold": float(summary["threshold"]),
        "expected_drift_share": expected_share,
        "actual_drift_share_restored": restored_share,
        "actual_configmap_restored": True,
        "started_at": started_at,
        "finished_at": datetime.now(UTC).isoformat(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Fire the dataset-drift alert with synthetic data, then restore real metrics"
    )
    parser.add_argument("--prometheus-url", default="http://127.0.0.1:9090")
    parser.add_argument("--context", default="kind-mlops")
    parser.add_argument("--timeout", type=int, default=420)
    parser.add_argument("--poll-interval", type=int, default=10)
    parser.add_argument("--output", type=Path, default=EVIDENCE_PATH)
    args = parser.parse_args()
    if args.timeout < 1 or args.poll_interval < 1:
        parser.error("--timeout and --poll-interval must be positive integers")

    evidence = run_demo(
        args.prometheus_url,
        args.context,
        args.timeout,
        args.poll_interval,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(evidence, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(evidence, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
