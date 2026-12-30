"""Exercise failure boundaries on an isolated, fully disposable lab stack."""

import json
from collections.abc import Callable
from subprocess import CalledProcessError
from time import monotonic, sleep
from typing import Any
from urllib.request import Request, urlopen
from uuid import UUID


def verify_runtime(
    base: str, cookie: str, get: Callable[[str], Any], run: Callable[..., str]
) -> None:
    def sql(statement: str) -> str:
        return run(
            "exec",
            "-T",
            "db",
            "psql",
            "-U",
            "forge",
            "-XAt",
            "-v",
            "ON_ERROR_STOP=1",
            "-c",
            statement,
        )

    run("up", "-d", "--wait", "--scale", "api=2", "api")
    workflow = get("/api/v1/lab")["workflow_version_id"]

    def post(path: str, key: str) -> str:
        data = (
            {}
            if path.endswith("replay")
            else {"strategy": "multi", "incident_id": "INC-001", "workflow_version_id": workflow}
        )
        request = Request(
            base + path,
            data=json.dumps(data).encode(),
            headers={
                "Cookie": cookie,
                "Idempotency-Key": key,
                "Origin": "http://127.0.0.1:5173",
                "X-CSRF-Token": get("/api/v1/csrf")["token"],
                "Content-Type": "application/json",
            },
        )
        with urlopen(request, timeout=30) as response:
            assert response.status == 202
            return str(UUID(json.load(response)["id"]))

    def crash(body: str) -> None:
        # Only the disposable exec process exits. Both API replicas remain alive.
        try:
            run("exec", "-T", "--index", "1", "api", "python", "-c", body)
        except CalledProcessError as exc:
            assert exc.returncode == 71, exc.returncode
        else:
            raise AssertionError("Expected interrupted worker")

    def until_done(run_id: str) -> None:
        deadline = monotonic() + 120
        while monotonic() < deadline:
            status = get("/api/v1/runs/" + run_id)["state"]
            if status == "succeeded":
                return
            assert status in ("running", "queued"), status
            sleep(1)
        raise RuntimeError("Worker recovery took longer than 120 seconds")

    parent = post("/api/v1/runs", "first")
    run("stop", "queue")
    assert sql("SELECT count(*) FROM outbox WHERE sent_at IS NULL") == "1"
    run("up", "-d", "--wait", "queue")
    crash("""
import os
from unittest.mock import patch
from apps.worker.investigation import tick
from packages.core.runtime import Settings
with patch("apps.worker.specialists.run_branch",side_effect=lambda *args:os._exit(71)):
    tick(Settings())
""")
    assert sql("SELECT count(*) FROM forge_checkpoint.checkpoints") != "0"
    started = monotonic()
    run("up", "-d", "--wait", "--scale", "worker=2", "worker")
    until_done(parent)
    recovered = monotonic() - started
    assert recovered <= 120
    run("stop", "worker")
    child = post("/api/v1/runs/" + parent + "/replay", "again")
    assert parent != child
    assert post("/api/v1/runs/" + parent + "/replay", "again") == child
    crash("""
import os
from unittest.mock import patch
from apps.worker.investigation import tick
from packages.core.runtime import Settings
with patch("redis.Redis.xack",side_effect=lambda *args:os._exit(71)):
    tick(Settings())
""")
    assert get("/api/v1/runs/" + child)["state"] == "succeeded"
    run("up", "-d", "--wait", "--scale", "worker=2", "worker")
    until_done(child)
    # Force a second transport delivery with the original generation, while preserving the committed ledger.
    org = sql("SELECT lab_tenant()")
    run(
        "exec",
        "-T",
        "queue",
        "redis-cli",
        "XADD",
        "af:" + org + ":runs",
        "*",
        "run",
        child,
        "generation",
        "1",
    )
    deadline = monotonic() + 100
    while monotonic() < deadline:
        counts = run(
            "exec",
            "-T",
            "queue",
            "redis-cli",
            "--raw",
            "XPENDING",
            "af:" + org + ":runs",
            "workers",
        ).splitlines()
        if counts and counts[0] == "0":
            break
        sleep(2)
    else:
        raise RuntimeError("Message has no owner")
    assert sql("SELECT count(*) FROM runs") == "2"
    assert sql(f"SELECT parent_id FROM runs WHERE id='{child}'") == parent
    assert sql("SELECT count(*) FROM outbox WHERE complete_at IS NULL") == "0"
    assert sql("SELECT count(*) FROM worker_leases WHERE expires_at>clock_timestamp()") == "0"
    assert sql(f"SELECT fence FROM worker_leases WHERE run_id='{parent}'") == "2"
    for run_id in (parent, child):
        trace = get("/api/v1/runs/" + run_id + "/events")["items"]
        assert [e["sequence"] for e in trace] == [1, 2, 3, 4]
        assert [e["kind"] for e in trace] == ["queued", "running", "report", "succeeded"]
        usage = get("/api/v1/runs/" + run_id + "/usage")["items"]
        assert len(usage) == 6 and all(v["attempts"] == 1 and v["amount"] is None for v in usage)
    assert get("/api/v1/runs/" + parent + "/report") == get("/api/v1/runs/" + child + "/report")
    print(
        f"Two replicas, broker restart, interrupted fan-out and post-commit crash passed, recovery {recovered:.2f}s"
    )


if __name__ == "__main__":
    from check_storage import main

    main(runtime=True)
