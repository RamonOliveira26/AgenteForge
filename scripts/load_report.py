"""Count every steady-state attempt. Latency samples include transport and decoding."""

from collections import defaultdict
from math import ceil
from typing import Any

ROUTES = {"queue": 500, "read": 500, "admit": 800, "sse": None}


def percent(values: list[float], p: float) -> float | None:
    return sorted(values)[ceil(len(values) * p) - 1] if values else None


def summarize(samples: list[dict[str, Any]], phase: str) -> dict[str, Any]:
    timings: dict[str, list[float]] = defaultdict(list)
    failures: dict[str, int] = defaultdict(int)
    for sample in samples:
        if sample["phase"] != phase or sample["route"] not in ROUTES:
            continue
        route = sample["route"]
        timings[route].append(sample["ms"])
        if not sample["ok"]:
            failures[route] += 1
    result = {}
    for route, limit in ROUTES.items():
        data = timings[route]
        count = len(data)
        errors = failures[route]
        p95 = percent(data, 0.95)
        status = "PASS" if count - errors >= 1000 else "BLOCKED"
        if count and (errors / count >= 0.01 or limit and p95 is not None and p95 > limit):
            status = "FAIL"
        result[route] = {
            "count": count,
            "errors": errors,
            "p95_ms": p95,
            "p99_ms": percent(data, 0.99),
            "status": status,
        }
    return result
