"""Fault injection scoped to a random, disposable Compose project."""

import json
import os
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from time import monotonic, sleep
from typing import Any
from urllib.request import Request, urlopen
from uuid import UUID

from tracking import atomic

TARGETS = {"worker", "queue", "collector", "api"}


def allow(project: str, base: str, service: str) -> None:
    if os.getenv("AF_PROFILE", "lab") != "lab" or service not in TARGETS:
        raise PermissionError("Unknown lab operation")
    if not re.fullmatch("af-db-[0-9a-f]{12}", project) or not re.fullmatch(
        r"http://127\.0\.0\.1:[1-9][0-9]{0,4}", base
    ):
        raise PermissionError("Expected disposable lab")


@contextmanager
def disruption(run: Callable[..., str], project: str, base: str, service: str) -> Iterator[None]:
    allow(project, base, service)
    try:
        run("stop", "-t", "5", service)
        yield
    finally:
        run("up", "--no-deps", "-d", "--wait", "--wait-timeout", "90", service)


def exercise(
    base: str, cookie: str, discovery: Callable[[str], Any], run: Callable[..., str], project: str
) -> None:
    allow(project, base, "worker")
    limit = monotonic() + 540
    records: list[dict[str, Any]] = []

    def sql(statement: str) -> str:
        return run("exec", "-T", "db", "psql", "-XAt", "-U", "forge", "-c", statement)

    def pending() -> int:
        return int(sql("SELECT count(*) FROM outbox WHERE complete_at IS NULL"))

    assert sql("SELECT count(*) FROM runs") == "0"
    assert (
        run(
            "exec",
            "-T",
            "api",
            "python",
            "-c",
            "from packages.core.runtime import Settings;print(Settings().inference)",
        )
        == "simulation"
    )
    run("up", "-d", "--wait", "collector", "jaeger", "worker")
    workflow = discovery("/api/v1/lab")["workflow_version_id"]

    def get(path: str) -> Any:
        with urlopen(Request(base + path, headers={"Cookie": cookie}), timeout=10) as response:
            return json.load(response)

    def start(key: str) -> str:
        if monotonic() > limit or pending():
            raise RuntimeError("Stop condition reached")
        body = json.dumps(
            {"workflow_version_id": workflow, "strategy": "single", "incident_id": "INC-001"}
        ).encode()
        req = Request(
            base + "/api/v1/runs",
            data=body,
            headers={
                "Cookie": cookie,
                "Idempotency-Key": key,
                "Origin": "http://127.0.0.1:5173",
                "X-CSRF-Token": get("/api/v1/csrf")["token"],
                "Content-Type": "application/json",
            },
        )
        with urlopen(req, timeout=15) as response:
            assert response.status == 202
            return str(UUID(json.load(response)["id"]))

    def finish(name: str, identifier: str, before: float, backlog: int) -> None:
        while monotonic() < min(limit, before + 120):
            state = get("/api/v1/runs/" + identifier)["state"]
            if state == "succeeded":
                break
            assert state in ("queued", "running", "retry_wait")
            sleep(1)
        else:
            raise TimeoutError(name)
        elapsed = monotonic() - before
        assert not pending()
        assert (
            sql(f"SELECT count(*) FROM events WHERE run_id='{identifier}' AND kind='report'") == "1"
        )
        assert sql(f"SELECT count(*) FROM usage_entries WHERE run_id='{identifier}'") == "2"
        records.append(
            {
                "fault": name,
                "seconds_until_verified": round(elapsed, 3),
                "queued_before_recovery": backlog,
                "queued_after_recovery": 0,
            }
        )
        print("Fault recovered", name, round(elapsed, 3), flush=True)

    with disruption(run, project, base, "worker"):
        job = start("worker")
        backlog = pending()
        assert backlog == 1
        before = monotonic()
    finish("worker", job, before, backlog)
    with disruption(run, project, base, "worker"):
        job = start("queue")
        with disruption(run, project, base, "queue"):
            assert pending() == 1
            before = monotonic()
    finish("queue", job, before, 1)
    job = start("api")
    with disruption(run, project, base, "api"):
        backlog = pending()
        before = monotonic()
    base = "http://" + run("port", "api", "8100")
    allow(project, base, "api")
    finish("api", job, before, backlog)
    with disruption(run, project, base, "collector"):
        before = monotonic()
        job = start("telemetry")
        finish("telemetry", job, before, pending())
    with disruption(run, project, base, "worker"):
        job = start("slow")
        backlog = pending()
        before = monotonic()
        # A delayed simulation adapter is confined to this temporary process.
        probe = run(
            "run",
            "--no-deps",
            "--rm",
            "-T",
            "worker",
            "python",
            "-c",
            """
import time
from apps.worker import baseline
from apps.worker.investigation import tick
from packages.core.runtime import Settings
class Slow(baseline.Deterministic):
    def events(self,request):
        time.sleep(3)
        print("simulation delayed")
        yield from super().events(request)
baseline.Deterministic=Slow
assert tick(Settings())
""",
        )
        assert "simulation delayed" in probe
        finish("slow", job, before, backlog)
    try:
        with disruption(run, project, base, "worker"):
            raise KeyboardInterrupt
    except KeyboardInterrupt:
        pass
    assert "worker" in run("ps", "--status", "running", "--services").splitlines()
    assert sql("SELECT count(*) FROM runs WHERE state='succeeded'") == "5"
    assert sql("SELECT count(*) FROM ticket_receipts") == "0"
    atomic(
        Path(".agentforge/evidence/078/recovery.json"),
        {"profile": "lab", "cases": records, "cancelled_cleanup": True},
    )
    print(
        "Five controlled disruptions, unique work, drained backlog and cancellation cleanup passed"
    )


if __name__ == "__main__":
    allow("af-db-000000000000", "http://127.0.0.1:1", "worker")
    from check_storage import main

    main(tracing=True, chaos=True)
