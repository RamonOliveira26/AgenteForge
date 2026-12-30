"""Capture real OTLP across an interrupted publish, retry and a worker."""

import hashlib
import json
import re
import secrets
from collections.abc import Callable
from time import monotonic, sleep
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen
from uuid import UUID


def verify_trace(
    base: str, cookie: str, get: Callable[[str], Any], run: Callable[..., str], *, agentops: bool=False
) -> None:
    def sql(query: str) -> str:
        return run(
            "exec", "-T", "db", "psql", "-U", "forge", "-XAt", "-v", "ON_ERROR_STOP=1", "-c", query
        )

    run("up", "-d", "--wait", "jaeger", "collector", "readers", "tickets")
    backend = "http://" + run("port", "jaeger", "16686")
    key = "should-not-appear-" + secrets.token_hex(10)
    handle = secrets.token_urlsafe(48)
    digest = hashlib.sha256(handle.encode()).hexdigest()
    sql(f"""INSERT INTO web_sessions(id,issuer,subject)
        SELECT '{digest}',issuer,subject FROM users u JOIN memberships m ON u.id=m.user_id
        WHERE 'Admin'=ANY(m.roles) AND u.issuer LIKE 'http%' LIMIT 1""")
    admin = "af_session=" + handle

    def post(route: str, body: dict[str, Any], session: str) -> Any:
        with urlopen(
            Request(base + "/api/v1/csrf", headers={"Cookie": session}), timeout=15
        ) as response:
            token = json.load(response)["token"]
        req = Request(
            base + "/api/v1/" + route,
            data=json.dumps(body).encode(),
            headers={
                "Content-Type": "application/json",
                "Cookie": session,
                "Origin": "http://127.0.0.1:5173",
                "Idempotency-Key": key + "-" + route,
                "X-CSRF-Token": token,
            },
        )
        with urlopen(req, timeout=30) as result:
            return json.load(result)

    workflow = post("showcase", {}, admin)["workflow_version_id"]
    body = {"incident_id": "INC-001", "workflow_version_id": workflow, "strategy": "single"}
    if agentops:
        body["request_ticket"]=True
    run_id = UUID(post("runs", body, cookie)["id"])
    trace_id = sql(f"SELECT split_part(traceparent,'-',2) FROM run_traces WHERE run_id='{run_id}'")
    assert re.fullmatch("[0-9a-f]{32}", trace_id)
    sleep(2)
    # Force a real outbox rollback after XADD. A duplicate delivery may follow.
    run(
        "exec",
        "-T",
        "-e",
        "AF_TRACE_SERVICE=worker",
        "api",
        "python",
        "-c",
        """
from apps.worker.delivery import publish
from packages.core.runtime import Settings
from redis import Redis
settings=Settings()
def cut():
    raise RuntimeError("interrupted")
with Redis.from_url(settings.redis_url.get_secret_value()) as queue:
    try:
        publish(settings,queue,cut)
    except RuntimeError as exc:
        assert str(exc)=="interrupted"
    else:
        raise AssertionError("Expected interruption")
    assert publish(settings,queue)==1
""",
    )
    run("up", "-d", "--wait", "worker")
    if agentops:
        from check_agentops import decide
        decide(base,run_id,admin,cookie,sql,get,post)
    deadline = monotonic() + 120
    route = f"/api/v1/runs/{run_id}"
    while get(route)["state"] != "succeeded":
        if monotonic() > deadline:
            raise TimeoutError("Trace workload")
        sleep(1)
    assert get(route + "/report")["finding"] == "schema_mismatch"
    assert sql(f"SELECT count(*) FROM events WHERE kind='report' AND run_id='{run_id}'") == "1"
    required = {
        "api.admit",
        "outbox.publish",
        "queue.send",
        "queue.receive",
        "worker.attempt",
        "graph.execute",
        "tool.read",
        "model.generate",
    }
    if agentops:
        required.add("tool.ticket")
    deadline = monotonic() + 60
    names: list[str] = []
    while monotonic() < deadline:
        try:
            with urlopen(backend + "/api/traces/" + trace_id, timeout=8) as response:
                payload = json.load(response)
            if payload.get("data"):
                spans = payload["data"][0]["spans"]
                names = [s["operationName"] for s in spans]
                if required.issubset(names) and names.count("outbox.publish") >= 2:
                    break
        except URLError:
            pass
        sleep(1)
    else:
        raise AssertionError(
            ("Trace missing", sorted(required - set(names)), names.count("outbox.publish"))
        )
    assert all(s["traceID"] == trace_id for s in spans)
    assert (
        max(
            tag["value"] for s in spans for tag in s.get("tags", []) if tag["key"] == "queue.age_ms"
        )
        >= 1500
    )
    logs = run("logs", "--no-color", "api", "worker", "collector", "jaeger")
    assert trace_id in logs
    for marker in (
        handle,
        cookie.split("=", 1)[1],
        key,
        "Review only supplied evidence",
        "{{sources}}",
        "log-042",
    ):
        if marker in logs or marker in json.dumps(payload):
            raise AssertionError("Private data in observability output")
    if agentops:
        from check_agentops import bundle
        bundle(run_id,get,sql,run,workflow,trace_id,names)
    print(
        "Trace path, delayed outbox, retry, unique result and redaction passed",
        trace_id,
        sorted(names),
    )


if __name__ == "__main__":
    from check_storage import main

    main(tracing=True)
