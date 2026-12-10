from __future__ import annotations

import argparse
import json
import statistics
import time
from concurrent.futures import Future, ThreadPoolExecutor
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

TITLES = (
    "Quantum field theory and particle physics",
    "Neural network optimization for large language models",
    "A study of numerical methods for partial differential equations",
    "Economic growth and financial markets",
)


def _request(api_url: str, title: str) -> tuple[float, str | None]:
    request = Request(
        f"{api_url.rstrip('/')}/predict",
        data=json.dumps({"title": title}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    started = time.perf_counter()
    try:
        with urlopen(request, timeout=10) as response:
            response.read()
            if not 200 <= response.status < 300:
                return time.perf_counter() - started, f"HTTP {response.status}"
    except (HTTPError, URLError, TimeoutError) as error:
        return time.perf_counter() - started, str(error)
    return time.perf_counter() - started, None


def run_load_test(
    api_url: str,
    duration_seconds: float,
    target_rps: float,
    titles: tuple[str, ...] = TITLES,
) -> dict[str, float | int]:
    if duration_seconds <= 0 or target_rps <= 0:
        raise ValueError("duration_seconds and target_rps must be positive")
    if not titles or any(not title.strip() for title in titles):
        raise ValueError("titles must contain non-empty values")

    intervals = int(duration_seconds * target_rps)
    latencies: list[float] = []
    errors = 0
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=min(64, max(1, int(target_rps * 2)))) as pool:
        pending: list[Future[tuple[float, str | None]]] = []
        for index in range(intervals):
            deadline = started + index / target_rps
            time.sleep(max(0.0, deadline - time.perf_counter()))
            pending.append(pool.submit(_request, api_url, titles[index % len(titles)]))
        for future in pending:
            latency, error = future.result()
            latencies.append(latency)
            errors += int(error is not None)

    if not latencies:
        raise ValueError("test duration and target rate scheduled no requests")
    sorted_latencies = sorted(latencies)
    p95_index = max(0, int(0.95 * len(sorted_latencies)) - 1)
    return {
        "requests": len(latencies),
        "errors": errors,
        "target_rps": target_rps,
        "achieved_rps": len(latencies) / (time.perf_counter() - started),
        "p50_seconds": statistics.median(latencies),
        "p95_seconds": sorted_latencies[p95_index],
        "max_seconds": max(latencies),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Load test TitleRouter /predict")
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--duration", type=float, default=60)
    parser.add_argument("--rps", type=float, default=20)
    parser.add_argument("--title", action="append", dest="titles")
    args = parser.parse_args()
    results = run_load_test(
        args.url,
        args.duration,
        args.rps,
        tuple(args.titles) if args.titles else TITLES,
    )
    print(json.dumps(results, indent=2, sort_keys=True))
    if results["errors"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
