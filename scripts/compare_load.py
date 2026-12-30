"""Recompute the fixed workload's budgets from the two raw lab captures."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from typing import Any

from load_report import ROUTES, percent, summarize


def inspect_capture(path: Path, stage: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((path / "result.json").read_bytes())
    expected = {
        "duration": 750,
        "users": 25,
        "workers": 6,
        "tenant_concurrency": 4,
        "profile": "lab",
        "provider": "simulation",
        "stage": stage,
    }
    if any(data.get(key) != value for key, value in expected.items()):
        raise ValueError("Unexpected exercise")
    raw = (path / "samples.json").read_bytes()
    if sha256(raw).hexdigest() != data["samples_sha256"]:
        raise ValueError("Changed samples")
    rows = json.loads(raw)["trials"]
    for phase in ("steady", "warmup", "peak"):
        if summarize(rows, phase) != data["http"][phase]:
            raise ValueError("Summary mismatch")
    jobs = json.loads((path / "jobs.json").read_bytes())["jobs"]
    admitted = data["http"]["steady"]["admit"]
    if len(jobs) != admitted["count"] - admitted["errors"] or len(jobs) != data["jobs"]:
        raise ValueError("Job count mismatch")
    times = [j["ms"] for j in jobs if j["state"] == "succeeded" and j["ms"] is not None]
    if len(times) != data["succeeded"] or percent(times, 0.95) != data["p95_finish_ms"]:
        raise ValueError("Completion mismatch")
    return data


def compare(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    if before["k6"] != after["k6"] or after["start_ms"] <= before["start_ms"]:
        raise ValueError("Expected two ordered runs on the same tool version")
    findings = {}
    statuses = []
    for name, limit in ROUTES.items():
        original = before["http"]["steady"][name]
        current = after["http"]["steady"][name]
        p = current["p95_ms"]
        delta = p - original["p95_ms"] if p is not None and original["p95_ms"] is not None else None
        findings[name] = {
            "p95_change_ms": delta,
            "margin_ms": limit - p if limit and p is not None else None,
            "samples_change": current["count"] - original["count"],
            "status": current["status"],
        }
        statuses.append(current["status"])
    elapsed = after["p95_finish_ms"]
    if (
        after["duplicates"]
        or after["succeeded"] != after["jobs"]
        or (elapsed is not None and elapsed > 10000)
    ):
        statuses.append("FAIL")
    if elapsed is None or after["succeeded"] < 1000:
        statuses.append("BLOCKED")
    result = "FAIL" if "FAIL" in statuses else "BLOCKED" if "BLOCKED" in statuses else "PASS"
    return {
        "routes": findings,
        "status": result,
        "finish_margin_ms": 10000 - elapsed if elapsed is not None else None,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    args = parser.parse_args()
    comparison = compare(
        inspect_capture(args.before, "before"), inspect_capture(args.after, "after")
    )
    print(json.dumps(comparison, indent=2))
    if comparison["status"] != "PASS":
        raise SystemExit(1)
    print("Paired lab workload and absolute performance budgets passed")
