"""Private, correlated artifact from a fresh admission and approved synthetic ticket."""

import json
from collections.abc import Callable
from pathlib import Path
from time import monotonic, sleep
from typing import Any
from urllib.error import HTTPError
from uuid import UUID

from tracking import atomic


def decide(
    base: str,
    identifier: UUID,
    admin: str,
    operator: str,
    sql: Callable[[str], str],
    get: Callable[[str], Any],
    post: Callable[..., Any],
) -> None:
    deadline = monotonic() + 90
    while get(f"/api/v1/runs/{identifier}")["state"] != "waiting_approval":
        if monotonic() > deadline:
            raise TimeoutError("AgentOps review")
        sleep(1)
    ref, digest = sql(
        f"SELECT id||'|'||digest FROM approvals WHERE run_id='{identifier}' AND status='waiting'"
    ).split("|")
    body = {
        "verdict": "approved",
        "reason": "AgentOps demonstration",
        "expected_version": 1,
        "digest": digest,
    }
    action = f"approvals/{UUID(ref)}/decisions"
    try:
        post(action, body, operator)
    except HTTPError as exc:
        assert exc.code == 403
    else:
        raise AssertionError("Operator authorized own request")
    post(action, body, admin)
    print("Separate reviewer, insufficient permission denial and approval passed")


def bundle(
    identifier: UUID,
    get: Callable[[str], Any],
    sql: Callable[[str], str],
    run: Callable[..., str],
    workflow: str,
    trace_id: str,
    names: list[str],
) -> None:
    from check_alerts import verify_notifications
    from check_metrics import query

    route = f"/api/v1/runs/{identifier}"
    snapshot = get(route)
    assert snapshot["id"] == str(identifier) and snapshot["workflow_version_id"] == workflow
    report = get(route + "/report")
    assert report["mode"] == "simulation" and report["action"] == "created"
    assert sorted(report["citations"]) == ["deploy-17", "log-042", "metric-09"]
    usage = get(route + "/usage")
    units = sum(i["units"] for i in usage["items"])
    assert (
        usage["run_id"] == str(identifier)
        and units > 0
        and all(i["amount"] is None for i in usage["items"])
    )
    assert units == int(sql(f"SELECT sum(quantity) FROM usage_entries WHERE run_id='{identifier}'"))
    agent = str(UUID(sql(f"SELECT version_id FROM run_agents WHERE run_id='{identifier}'")))
    events = get(route + "/events?limit=100")["items"]
    assert all(item["run_id"] == str(identifier) for item in events)
    timeline = [row["kind"] for row in events]
    assert (
        timeline.count("waiting_approval")
        == timeline.count("report")
        == timeline.count("succeeded")
        == 1
    )
    assert (
        sql(f"SELECT count(*) FROM approvals WHERE run_id='{identifier}' AND status='approved'")
        == "1"
    )
    verify_notifications(run)
    deadline = monotonic() + 45
    while monotonic() < deadline:
        totals = query(run, 'sum(af_tokens_total{job="worker"})')
        if totals and float(totals[0]["value"][1]) == units:
            break
        sleep(2)
    else:
        raise AssertionError("Worker scrape does not reconcile")
    observed = run(
        "exec",
        "-T",
        "api",
        "python",
        "-c",
        """from urllib.request import urlopen
with urlopen("http://receiver:9412/events",timeout=5) as r:
    print(r.read().decode())
""",
    )
    transitions = [r["state"] for r in json.loads(observed) if r["name"] == "QueueStalled"]
    assert transitions == ["firing", "resolved"]
    reports = get("/api/v1/campaigns")
    assert any(row["campaign"]["mode"] == "local" for row in reports)
    data = {
        "id": str(identifier),
        "case": snapshot["incident_id"],
        "workflow": workflow,
        "agent": agent,
        "mode": "simulation",
        "events": timeline,
        "trace": trace_id,
        "operations": sorted(names),
        "usage": {"estimated_tokens": units, "amount": None},
        "ticket": "created",
        "approval": "approved",
        "reference": {
            "finding_match": report["finding"] == "schema_mismatch",
            "citations_match": True,
        },
        "controlled_alert": {
            "name": "QueueStalled",
            "states": transitions,
            "source": "injected in same lab, not caused by run",
        },
        "offline_campaigns": [
            {"sha256": row["campaign"]["evidence"], "eligible": row["eligible"]} for row in reports
        ],
    }
    if any(
        marker in json.dumps(data)
        for marker in ("af_session", "Bearer ", "http://", "password", "postgresql:", "{{sources}}")
    ):
        raise ValueError("Unexpected sensitive marker")
    atomic(Path(".agentforge/evidence/070/agentops.json"), data)
    print("AgentOps revision, trace, alerts, tokens, reviewer, ticket and reference checks passed")


if __name__ == "__main__":
    from check_storage import main

    main(agentops=True)
