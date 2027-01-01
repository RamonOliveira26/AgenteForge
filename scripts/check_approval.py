"""Disposable approvals fixture, including an API and worker restart."""

import json
from collections.abc import Callable
from time import monotonic, sleep
from typing import Any
from urllib.request import Request, urlopen
from uuid import UUID


def verify_approvals(base: str, cookie: str, run: Callable[..., str], *, recovery: bool=False) -> None:
    def get(route: str) -> Any:
        with urlopen(Request(base + route, headers={"Cookie": cookie}), timeout=15) as response:
            return json.load(response)

    def sql(query: str) -> str:
        return run(
            "exec", "-T", "db", "psql", "-U", "forge", "-XAt", "-v", "ON_ERROR_STOP=1", "-c", query
        )

    run("up", "-d", "--wait", "worker")
    workflow = get("/api/v1/lab")["workflow_version_id"]

    def ask(
        key: str, incident: str = "INC-001", strategy: str = "multi", request_ticket: bool = True
    ) -> str:
        data = {
            "incident_id": incident,
            "workflow_version_id": workflow,
            "strategy": strategy,
            "request_ticket": request_ticket,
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

    run("up", "-d", "--wait", "tickets")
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

    import hashlib
    import secrets
    from concurrent.futures import ThreadPoolExecutor
    from urllib.error import HTTPError

    handle = secrets.token_urlsafe(48)
    digest = hashlib.sha256(handle.encode()).hexdigest()
    sql(f"""INSERT INTO web_sessions(id,issuer,subject)
        SELECT '{digest}',issuer,subject FROM users u JOIN memberships m ON m.user_id=u.id
        WHERE 'Approver'=ANY(m.roles) AND u.issuer LIKE 'http%' LIMIT 1""")
    approver = "af_session=" + handle

    def choose(approval: str, verdict: str, who: str = approver) -> int:
        with urlopen(
            Request(base + "/api/v1/csrf", headers={"Cookie": who}), timeout=10
        ) as response:
            proof = json.load(response)["token"]
        data = {
            "verdict": verdict,
            "reason": "Synthetic review",
            "expected_version": 1,
            "digest": approval[37:],
        }
        req = Request(
            base + "/api/v1/approvals/" + approval[:36] + "/decisions",
            data=json.dumps(data).encode(),
            headers={
                "Cookie": who,
                "Content-Type": "application/json",
                "Origin": "http://127.0.0.1:5173",
                "Idempotency-Key": secrets.token_hex(12),
                "X-CSRF-Token": proof,
            },
        )
        try:
            with urlopen(req, timeout=30) as reply:
                return int(reply.status)
        except HTTPError as error:
            return error.code

    if recovery:
        from check_recovery import recover
        assert choose(saved,"approved")==200
        until(paused,"succeeded")
        removed=ask("tombstone",strategy="single",request_ticket=False)
        until(removed,"succeeded")
        waiting=ask("pending")
        until(waiting,"waiting_approval")
        run("stop","worker")
        cancelled=ask("cancel-before-backup",strategy="single",request_ticket=False)
        cancel_request = Request(
            base + "/api/v1/runs/" + cancelled + "/cancel", data=b"{}",
            headers={
                "Cookie":cookie,"Content-Type":"application/json",
                "Origin":"http://127.0.0.1:5173",
                "Idempotency-Key":"cancel-before-copy",
                "X-CSRF-Token":get("/api/v1/csrf")["token"],
            },
        )
        with urlopen(cancel_request,timeout=30) as reply:
            assert json.load(reply)["state"]=="cancelled"
        queued=ask("delivery",strategy="single",request_ticket=False)
        recover(run,sql,waiting,paused,removed,queued,cancelled)
        return
    assert choose(saved, "approved", cookie) == 403
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda verdict: choose(saved, verdict), ["approved", "denied"]))
    assert sorted(responses) == [200, 409], responses
    until(paused, "succeeded")
    assert sql("SELECT count(*) FROM decision_log WHERE verdict IN ('approved','denied')") == "1"
    assert sql("SELECT count(*) FROM audit_log WHERE action='approval.decision'") == "3"
    assert sql("SELECT count(*) FROM events WHERE kind='report'") == "1"
    late = ask("late")
    until(late, "waiting_approval")
    run("stop", "worker")
    item = sql("SELECT id||'|'||digest FROM approvals WHERE status='waiting'")
    sql("UPDATE approvals SET expires_at=now()-interval '1 second' WHERE status='waiting'")
    assert choose(item, "approved") == 410
    run("up", "-d", "--wait", "worker")
    until(late, "succeeded")
    forgotten = ask("forgotten")
    until(forgotten, "waiting_approval")
    sql("UPDATE approvals SET expires_at=now()-interval '1 second' WHERE status='waiting'")
    until(forgotten, "succeeded")
    assert sql(f"SELECT status FROM approvals WHERE run_id='{forgotten}'") == "expired"
    changed = ask("changed")
    until(changed, "waiting_approval")
    item = sql("SELECT id||'|'||digest FROM approvals WHERE status='waiting'")
    sql(
        "UPDATE approvals SET args=jsonb_set(args,'{incident_id}',to_jsonb('INC-003'::text)) WHERE status='waiting'"
    )
    assert choose(item, "approved") == 409
    until(changed, "succeeded")
    assert sql(f"SELECT status FROM approvals WHERE run_id='{changed}'") == "invalid"
    positive = ask("confirm-lost")
    until(positive, "waiting_approval")
    run("stop", "worker")
    target = sql("SELECT id||'|'||digest FROM approvals WHERE status='waiting'")
    assert choose(target, "approved") == 200
    # Simulate the caller disappearing after the simulator commits and before the local receipt.
    program = """
from apps.worker.tickets import request_ticket
from packages.core.runtime import Settings
from packages.storage.scope import local_scope
import sys
with local_scope(Settings()) as conn:
    item=conn.execute("SELECT * FROM approvals WHERE id=%s",(sys.argv[1],)).fetchone()
    request_ticket(item)
"""
    run("run", "--rm", "--no-deps", "-T", "worker", "python", "-c", program, target[:36])
    assert sql(f"SELECT count(*) FROM ticket_receipts WHERE approval_id='{target[:36]}'") == "0"
    run("restart", "tickets")
    run("up", "-d", "--wait", "worker", "tickets")
    until(positive, "succeeded")
    receipt = sql(f"SELECT receipt FROM ticket_receipts WHERE approval_id='{target[:36]}'")
    assert len(receipt) == 36
    run(
        "exec",
        "-T",
        "worker",
        "python",
        "-c",
        program.replace(
            "    request_ticket(item)",
            """
    from apps.worker.tickets import reconcile_ticket
    for _ in range(2):
        reply=request_ticket(item,"compensate")
        assert str(reply.receipt)==sys.argv[2] and reply.state=="compensated"
    assert reconcile_ticket(conn,item)==reply
""",
        ),
        target[:36],
        receipt,
    )
    run(
        "exec",
        "-T",
        "tickets",
        "python",
        "-c",
        """
import sqlite3,sys
db=sqlite3.connect("/tickets/state.db")
assert db.execute("SELECT count(*) FROM tickets WHERE approval=? AND receipt=?",sys.argv[1:]).fetchone()==(1,)
assert db.execute("SELECT action FROM actions WHERE receipt=? ORDER BY action",(sys.argv[2],)).fetchall()==[("compensate",),("create",)]
""",
        target[:36],
        receipt,
    )
    assert (
        sql(f"SELECT status FROM ticket_receipts WHERE approval_id='{target[:36]}'")
        == "compensated"
    )
    print("External creation, lost receipt, restart, reconciliation and double compensation passed")
    removed = ask("revoke")
    until(removed, "waiting_approval")
    run("stop", "worker")
    item = sql("SELECT id||'|'||digest FROM approvals WHERE status='waiting'")
    assert choose(item, "approved") == 200
    sql("UPDATE memberships SET status='disabled' WHERE 'Approver'=ANY(roles)")
    run("up", "-d", "--wait", "worker")
    until(removed, "succeeded")
    assert sql(f"SELECT status FROM approvals WHERE run_id='{removed}'") == "invalid"
    assert sql(f"SELECT count(*) FROM events WHERE run_id='{removed}' AND kind='ticket'") == "0"
    print("Concurrent approval and refusal, expiry, self-denial and revocation before use passed")

    admin_handle = secrets.token_urlsafe(48)
    admin_digest = hashlib.sha256(admin_handle.encode()).hexdigest()
    sql(f"""INSERT INTO web_sessions(id,issuer,subject)
        SELECT '{admin_digest}',issuer,subject FROM users u JOIN memberships m ON u.id=m.user_id
        WHERE 'Admin'=ANY(m.roles) AND u.issuer LIKE 'http%' LIMIT 1""")

    def install() -> dict[str, Any]:
        admin = "af_session=" + admin_handle
        with urlopen(Request(base + "/api/v1/csrf", headers={"Cookie": admin}), timeout=10) as resp:
            csrf = json.load(resp)["token"]
        req = Request(
            base + "/api/v1/showcase",
            data=b"{}",
            headers={
                "Cookie": admin,
                "Content-Type": "application/json",
                "Origin": "http://127.0.0.1:5173",
                "Idempotency-Key": secrets.token_hex(16),
                "X-CSRF-Token": csrf,
            },
        )
        with urlopen(req, timeout=30) as reply:
            return dict(json.load(reply))

    initial = install()
    assert install() == initial
    workflow = initial["workflow_version_id"]
    assert sql("SELECT count(*) FROM workflow_versions WHERE name='triage-v1'") == "1"
    sql("UPDATE memberships SET status='active' WHERE 'Approver'=ANY(roles)")
    run("up", "-d", "--wait", "readers", "tickets", "worker")
    for index in range(1, 4):
        current = ask(f"show-{index}", f"INC-{index:03}")
        if index != 2:
            until(current, "waiting_approval")
            proposal = sql("SELECT id||'|'||digest FROM approvals WHERE status='waiting'")
            assert choose(proposal, "approved" if index == 1 else "denied") == 200
        until(current, "succeeded")
        report = get("/api/v1/runs/" + current + "/report")
        assert report["action"] == ("created" if index == 1 else "none")
        if index == 2:
            assert report["confidence"] == "unknown"
        single = ask(f"solo-{index}", f"INC-{index:03}", "single", False)
        until(single, "succeeded")
        solo = get("/api/v1/runs/" + single + "/report")
        assert solo["citations"] == report["citations"]
        assert solo["finding"] == report["finding"]

        def sources(identifier: str) -> str:
            return sql(
                f"SELECT source_id,digest FROM run_sources WHERE run_id='{identifier}' ORDER BY source_id"
            )

        assert sources(current) == sources(single) and "procedure-triage-v1" in sources(single)
    print("Idempotent showcase, three scenarios, decisions and source parity passed")

    paused = ask("show-cancel")
    until(paused, "waiting_approval")
    pending = sql(f"SELECT id||'|'||digest FROM approvals WHERE run_id='{paused}'")
    cancel = Request(
        base + "/api/v1/runs/" + paused + "/cancel",
        data=b"{}",
        headers={
            "Cookie": cookie,
            "Content-Type": "application/json",
            "Origin": "http://127.0.0.1:5173",
            "Idempotency-Key": "cancel-paused",
            "X-CSRF-Token": get("/api/v1/csrf")["token"],
        },
    )
    with urlopen(cancel, timeout=30) as result:
        assert json.load(result)["state"] == "cancelled"
    assert choose(pending, "approved") == 409
    assert sql(f"SELECT count(*) FROM ticket_receipts WHERE approval_id='{pending[:36]}'") == "0"
    assert not any(row["run_id"] == paused for row in get("/api/v1/approvals"))
    for service in ("api", "worker", "readers"):
        run(
            "exec",
            "-T",
            service,
            "python",
            "-c",
            "from pathlib import Path; assert not Path('/srv/evals').exists()",
        )
    print("Cancelled review, isolation from answer keys and no side effects passed")


if __name__ == "__main__":
    from check_storage import main

    main(approval=True)
