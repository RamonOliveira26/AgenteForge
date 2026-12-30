"""Check one clean Prometheus against an isolated, seeded lab."""

import json
from collections.abc import Callable
from time import monotonic, sleep
from typing import Any
from urllib.request import Request, urlopen
from uuid import UUID


def query(run: Callable[..., str], expr: str) -> list[dict[str, Any]]:
    response = run(
        "exec",
        "-T",
        "api",
        "python",
        "-c",
        """
import sys
from urllib.parse import urlencode
from urllib.request import urlopen
with urlopen("http://prometheus:9090/api/v1/query?"+urlencode({"query":sys.argv[1]}),timeout=10) as r:
    print(r.read().decode())
""",
        expr,
    )
    data = json.loads(response)
    assert data["status"] == "success"
    return list(data["data"]["result"])


def verify_metrics(
    base: str, cookie: str, get: Callable[[str], Any], run: Callable[..., str]
) -> None:
    run("up", "-d", "--wait", "worker", "tickets", "readers", "prometheus")
    workflow = get("/api/v1/lab")["workflow_version_id"]
    token = get("/api/v1/csrf")["token"]
    seen = set()

    def series() -> list[dict[str, Any]]:
        return query(run, '{__name__=~"af_.+",environment="lab"}')

    def count(rows: list[dict[str, Any]], name: str, service: str) -> int:
        matches = [r for r in rows if r["metric"]["__name__"] == name]
        assert all(r["metric"]["job"] == service for r in matches)
        return sum(int(float(r["value"][1])) for r in matches)

    reference = None
    for index in range(25):
        body = {
            "strategy": "single",
            "workflow_version_id": workflow,
            "incident_id": ("INC-001", "INC-002")[index % 2],
        }
        req = Request(
            base + "/api/v1/runs",
            data=json.dumps(body).encode(),
            headers={
                "Cookie": cookie,
                "Content-Type": "application/json",
                "Idempotency-Key": str(index),
                "Origin": "http://127.0.0.1:5173",
                "X-CSRF-Token": token,
            },
        )
        with urlopen(req, timeout=30) as response:
            identifier = UUID(json.load(response)["id"])
        assert identifier not in seen
        seen.add(identifier)
        end = monotonic() + 90
        while get("/api/v1/runs/" + str(identifier))["state"] != "succeeded":
            if monotonic() > end:
                raise TimeoutError("Measurement run")
            sleep(1)
        if len(seen) in (5, 25):
            deadline = monotonic() + 45
            while True:
                rows = series()
                if count(rows, "af_finished_total", "worker") == len(seen) and count(
                    rows, "af_admitted_total", "api"
                ) == len(seen):
                    break
                if monotonic() > deadline:
                    raise AssertionError("Prometheus and storage disagree")
                sleep(2)
            assert count(rows, "af_attempts_total", "worker") == len(seen)
            assert count(rows, "af_abstentions_total", "worker") == len(seen) // 2
            keys = {tuple(sorted(r["metric"].items())) for r in rows}
            for row in rows:
                assert set(row["metric"]) <= {
                    "__name__",
                    "environment",
                    "instance",
                    "job",
                    "state",
                    "measurement",
                    "operation",
                    "outcome",
                    "le",
                    "reason",
                }
            if reference is not None:
                assert keys == reference
            reference = keys
    totals = run(
        "exec",
        "-T",
        "db",
        "psql",
        "-U",
        "forge",
        "-XAtc",
        "SELECT count(*),(SELECT sum(quantity) FROM usage_entries) FROM runs WHERE state='succeeded'",
    )
    assert totals == f"{len(seen)}|{count(rows, 'af_tokens_total', 'worker')}"
    assert not any(str(identifier) in json.dumps(rows) for identifier in seen)
    print("Stable private scrape, persisted counts and token ledger passed", len(seen), len(rows))


if __name__ == "__main__":
    from check_storage import main

    main(metrics=True)
