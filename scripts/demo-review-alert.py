from __future__ import annotations

import argparse
import json
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.request import Request, urlopen

ALERT_NAME = "TitleRouterHighReviewShare"
TEST_TITLE = "A study of the cosmos"
CLEANUP_PROGRAM = """
import json
import sqlite3
import sys

review_ids = json.load(sys.stdin)
with sqlite3.connect("/var/lib/titlerouter/reviews.sqlite3", timeout=10) as connection:
    connection.executemany(
        "DELETE FROM reviews WHERE review_id = ?",
        ((review_id,) for review_id in review_ids),
    )
    print(json.dumps({"deleted": connection.total_changes}))
"""


def _request_json(url: str, payload: dict[str, str] | None = None) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"} if data is not None else {},
        method="POST" if data is not None else "GET",
    )
    with urlopen(request, timeout=10) as response:
        return json.load(response)


def _review_alert_state(prometheus_url: str) -> str:
    result = _request_json(f"{prometheus_url.rstrip('/')}/api/v1/alerts")
    for alert in result["data"]["alerts"]:
        if alert.get("labels", {}).get("alertname") == ALERT_NAME:
            return alert["state"]
    return "inactive"


def _cleanup_review_items(context: str, review_ids: list[str]) -> int:
    if not review_ids:
        return 0
    result = subprocess.run(
        [
            "kubectl",
            "--context",
            context,
            "exec",
            "-i",
            "-n",
            "titlerouter",
            "deployment/titlerouter",
            "-c",
            "api",
            "--",
            "python",
            "-c",
            CLEANUP_PROGRAM,
        ],
        input=json.dumps(review_ids),
        capture_output=True,
        check=True,
        text=True,
    )
    deleted = int(json.loads(result.stdout)["deleted"])
    if deleted != len(review_ids):
        raise RuntimeError(
            f"Expected to remove {len(review_ids)} test rows, removed {deleted}"
        )
    return deleted


def run_demo(
    api_url: str,
    prometheus_url: str,
    context: str,
    duration_seconds: int,
    interval_seconds: int,
) -> dict[str, str | int]:
    review_ids: list[str] = []
    started_at = datetime.now(UTC).isoformat()
    deadline = time.monotonic() + duration_seconds
    alert_state = "inactive"
    try:
        while time.monotonic() < deadline:
            result = _request_json(
                f"{api_url.rstrip('/')}/predict", {"title": TEST_TITLE}
            )
            if not result["review_required"] or not result["review_id"]:
                raise RuntimeError("The test title did not enter the review queue")
            review_ids.append(result["review_id"])
            alert_state = _review_alert_state(prometheus_url)
            print(
                f"requests={len(review_ids)} alert={alert_state}",
                flush=True,
            )
            if alert_state == "firing":
                break
            time.sleep(interval_seconds)
    finally:
        removed = _cleanup_review_items(context, review_ids)

    evidence: dict[str, str | int] = {
        "alert": ALERT_NAME,
        "state": alert_state,
        "test_requests": len(review_ids),
        "test_rows_removed": removed,
        "started_at": started_at,
        "finished_at": datetime.now(UTC).isoformat(),
    }
    if alert_state != "firing":
        raise RuntimeError(
            f"{ALERT_NAME} did not reach firing after {duration_seconds} seconds"
        )
    return evidence


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Exercise the review-share alert and remove generated test rows"
    )
    parser.add_argument("--api-url", default="http://127.0.0.1:8000")
    parser.add_argument("--prometheus-url", default="http://127.0.0.1:9090")
    parser.add_argument("--context", default="kind-mlops")
    parser.add_argument("--duration", type=int, default=420)
    parser.add_argument("--interval", type=int, default=10)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("reports/phase3/evidence/review-share-alert.json"),
    )
    args = parser.parse_args()
    if args.duration < 1 or args.interval < 1:
        parser.error("--duration and --interval must be positive integers")

    evidence = run_demo(
        args.api_url,
        args.prometheus_url,
        args.context,
        args.duration,
        args.interval,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(evidence, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(evidence, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
