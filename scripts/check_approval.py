"""Disposable approvals fixture, including an API and worker restart."""

import json
from collections.abc import Callable
from time import monotonic, sleep
from typing import Any
from urllib.request import Request, urlopen
from uuid import UUID


def verify_approvals(base: str, cookie: str, run: Callable[..., str]) -> None:
    def get(route: str) -> Any:
        with urlopen(Request(base + route, headers={"Cookie": cookie}), timeout=15) as response:
            return json.load(response)

    def sql(query: str) -> str:
        return run(
            "exec", "-T", "db", "psql", "-U", "forge", "-XAt", "-v", "ON_ERROR_STOP=1", "-c", query
        )

    run("up", "-d", "--wait", "worker")
    workflow = get("/api/v1/lab")["workflow_version_id"]

    def ask(key: str, incident: str = "INC-001") -> str:
        data = {
            "incident_id": incident,
            "workflow_version_id": workflow,
            "strategy": "multi",
            "request_ticket": True,
        }
        req = Request(
            base + "/api/v1/runs",
            data=json.dumps(data).encode(),
            headers={
                "Cookie": cookie,
                "Content-Type": "application/json",
                "Origin": "http://127.0.0.1:5173",
                "Idempotency-Key": key,
                "X-CSRF-Token": get("/api/v1/csrf")["token"],
            },
        )
        with urlopen(req, timeout=30) as response:
            return str(UUID(json.load(response)["id"]))

    def until(key: str, state: str) -> None:
        end = monotonic() + 90
        while monotonic() < end:
            status = get("/api/v1/runs/" + key)["state"]
            if status == state:
                return
            assert status not in ("expired", "failed", "cancelled", "succeeded"), status
            sleep(1)
        raise TimeoutError(state)

    paused = ask("review")
    until(paused, "waiting_approval")
    saved = sql("SELECT id||'|'||digest FROM approvals WHERE status='waiting'")
    assert len(saved) == 101
    assert sql("SELECT count(*) FROM worker_leases WHERE expires_at>clock_timestamp()") == "0"
    assert sql("SELECT count(*) FROM outbox WHERE complete_at IS NULL") == "0"
    assert sql("SELECT count(*) FROM events WHERE kind IN ('report','ticket')") == "0"
    run("stop", "api", "worker", "db", "queue")
    run("up", "-d", "--wait", "api", "worker")
    base = "http://" + run("port", "api", "8100")
    assert ask("review") == paused
    assert get("/api/v1/runs/" + paused)["state"] == "waiting_approval"
    assert sql("SELECT id||'|'||digest FROM approvals WHERE status='waiting'") == saved
    assert sql("SELECT count(*) FROM approvals") == "1"
    assert sql("SELECT count(*) FROM events WHERE kind IN ('report','ticket')") == "0"
    print("Approval interruption, restart, stable snapshot and released worker passed")


if __name__ == "__main__":
    from check_storage import main

    main(approval=True)
