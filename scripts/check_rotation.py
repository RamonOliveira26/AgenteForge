"""Switch synthetic credentials only in a random throwaway lab project."""

import json
import os
import secrets
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path
from time import monotonic, sleep
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import UUID

from tracking import atomic

TOGGLE = """
import sys,os,psycopg
from uuid import UUID
from psycopg.rows import dict_row
from packages.storage.containment import switch
from packages.storage.catalog import resolve
with psycopg.connect(os.environ['AF_DATABASE_URL'],row_factory=dict_row) as c:
    org,actor,workflow=map(UUID,sys.argv[1:4])
    stop=sys.argv[4]=='pause'
    for name in ('admission','ticket'):
        switch(c,org,actor,name,stop)
        switch(c,org,actor,name,stop)
    try:
        resolve(c,org,workflow,'ticket')
    except PermissionError:
        assert stop
    else:
        assert not stop
"""


def verify_rotation(
    base: str, cookie: str, get: Callable[[str], Any], run: Callable[..., str], path: Path
) -> None:
    if os.getenv("AF_PROFILE", "lab") != "lab":
        raise PermissionError("Lab only")
    start = monotonic()

    def sql(q: str) -> str:
        return run(
            "exec", "-T", "db", "psql", "-U", "forge", "-XAtq", "-v", "ON_ERROR_STOP=1", "-c", q
        )

    org = UUID(sql("SELECT lab_tenant()"))
    actor = UUID(
        sql(
            "SELECT user_id FROM memberships WHERE tenant_id=lab_tenant() AND 'Admin'=ANY(roles) LIMIT 1"
        )
    )
    workflow = get("/api/v1/lab")["workflow_version_id"]

    def admit(session: str, key: str) -> str:
        with urlopen(
            Request(base + "/api/v1/csrf", headers={"Cookie": session}), timeout=15
        ) as response:
            csrf = json.load(response)["token"]
        with urlopen(
            Request(
                base + "/api/v1/runs",
                data=json.dumps(
                    {
                        "workflow_version_id": workflow,
                        "incident_id": "INC-001",
                        "strategy": "multi" if key == "confirmed" else "single",
                        "request_ticket": key == "confirmed",
                    }
                ).encode(),
                headers={
                    "Cookie": session,
                    "Origin": "http://127.0.0.1:5173",
                    "X-CSRF-Token": csrf,
                    "Idempotency-Key": key,
                    "Content-Type": "application/json",
                },
            ),
            timeout=20,
        ) as response:
            return str(UUID(json.load(response)["id"]))

    def until(job: str, expected: str = "succeeded") -> None:
        deadline = monotonic() + 100
        while sql(f"SELECT state FROM runs WHERE id='{job}'") != expected:
            if monotonic() > deadline:
                raise TimeoutError("Rotation worker")
            sleep(1)

    def toggle(action: str) -> None:
        run(
            "run",
            "-T",
            "--rm",
            "migrate",
            "python",
            "-c",
            TOGGLE,
            str(org),
            str(actor),
            workflow,
            action,
        )

    run("up", "-d", "--wait", "worker", "tickets")
    first = admit(cookie, "confirmed")
    until(first, "waiting_approval")
    approval, proof = sql("SELECT id,digest FROM approvals WHERE status='waiting'").split("|")
    reviewer = secrets.token_urlsafe(48)
    handle = sha256(reviewer.encode()).hexdigest()
    sql(f"""INSERT INTO web_sessions(id,issuer,subject)
        SELECT '{handle}',issuer,subject FROM users u JOIN memberships m ON m.user_id=u.id
        WHERE 'Approver'=ANY(m.roles) AND u.issuer LIKE 'http%' LIMIT 1""")
    headers = {"Cookie": "af_session=" + reviewer}
    with urlopen(Request(base + "/api/v1/csrf", headers=headers), timeout=15) as reply:
        headers["X-CSRF-Token"] = json.load(reply)["token"]
    headers.update(
        {
            "Idempotency-Key": "independent-approval",
            "Origin": "http://127.0.0.1:5173",
            "Content-Type": "application/json",
        }
    )
    decision = json.dumps(
        {
            "verdict": "approved",
            "digest": proof,
            "expected_version": 1,
            "reason": "Synthetic rotation test",
        }
    ).encode()
    with urlopen(
        Request(
            base + "/api/v1/approvals/" + str(UUID(approval)) + "/decisions",
            data=decision,
            headers=headers,
        ),
        timeout=20,
    ) as reply:
        assert reply.status == 200
    until(first)
    receipt = UUID(sql("SELECT receipt FROM ticket_receipts WHERE status='created'"))
    sql(f"DELETE FROM web_sessions WHERE id='{handle}'")
    run("stop", "worker")
    job = admit(cookie, "queued")
    try:
        toggle("pause")
        try:
            admit(cookie, "refused")
        except HTTPError as error:
            assert error.code == 503
        else:
            raise AssertionError("Admission still enabled")
        program = Path("scripts/rotation.py").read_text(encoding="utf8")
        run(
            "run",
            "--rm",
            "--no-deps",
            "-T",
            "migrate",
            "python",
            "-c",
            program + "\nimport sys\nrotate_provider(Path('/tmp'),UUID(sys.argv[1]))",
            str(org),
        )
        replacement = secrets.token_urlsafe(48)
        digest = sha256(replacement.encode()).hexdigest()
        old = sha256(cookie.split("=", 1)[1].encode()).hexdigest()
        new = "af_session=" + replacement
        sql(
            f"INSERT INTO web_sessions(id,issuer,subject) SELECT '{digest}',issuer,subject FROM web_sessions WHERE id='{old}'"
        )
        for session in (cookie, new):
            with urlopen(
                Request(base + "/api/v1/lab", headers={"Cookie": session}), timeout=15
            ) as response:
                assert response.status == 200
        sql(f"DELETE FROM web_sessions WHERE id='{old}'")
        try:
            get("/api/v1/lab")
        except HTTPError as error:
            assert error.code == 401
        else:
            raise AssertionError("Previous session survived")
        # The existing API keeps the previous DSN. Use it once to verify invalidation.
        lines = path.read_text().splitlines()
        replacement_file = path.with_suffix(".next")
        replacement_file.write_text(
            "".join(
                ("APP_PASSWORD=" + secrets.token_hex(32) if x.startswith("APP_PASSWORD=") else x)
                + "\n"
                for x in lines
            )
        )
        replacement_file.chmod(0o600)
        replacement_file.replace(path)
        run(
            "run",
            "-T",
            "--rm",
            "migrate",
            "python",
            "-c",
            """
import os,psycopg
from psycopg import sql
with psycopg.connect(os.environ['AF_DATABASE_URL']) as c:
    c.execute(sql.SQL("ALTER ROLE forge_app PASSWORD {}").format(sql.Literal(os.environ['AF_RUNTIME_PASSWORD'])))
""",
        )
        run(
            "exec",
            "-T",
            "api",
            "python",
            "-c",
            """
import os,psycopg
try:
    with psycopg.connect(os.environ['AF_DATABASE_URL'],connect_timeout=4):
        raise AssertionError("Previous database credential accepted")
except psycopg.OperationalError as e:
    assert 'password authentication failed' in str(e)
""",
        )
        run("up", "-d", "--no-deps", "--force-recreate", "--wait", "worker", "api")
        base = "http://" + run("port", "api", "8100")
        until(job)
    finally:
        toggle("resume")
    assert admit(new, "confirmed") == first
    last = admit(new, "continued")
    until(last)
    assert sql("SELECT count(*) FROM runs") == "3"
    assert sql("SELECT count(*) FROM events WHERE kind='report'") == "3"
    assert sql("SELECT count(*) FROM emergency_controls") == "4"
    assert sql("SELECT receipt FROM ticket_receipts") == str(receipt)
    assert sql("SELECT count(*) FROM outbox WHERE complete_at IS NULL") == "0"
    run(
        "exec",
        "-T",
        "tickets",
        "python",
        "-c",
        """
import sys,sqlite3
with sqlite3.connect('file:/tickets/state.db?mode=ro',uri=True) as db:
    assert db.execute("SELECT action, receipt FROM actions").fetchall()==[('create',sys.argv[1])]
""",
        str(receipt),
    )
    atomic(
        Path(".agentforge/evidence/079/rotation.json"),
        {
            "author": str(actor),
            "profile": "lab",
            "duration_s": round(monotonic() - start, 3),
            "actions": ["paused", "provider", "session", "database", "resumed"],
            "confirmed_tickets": 1,
            "reports": 3,
            "pending_recovered": True,
        },
    )
    print(
        "Provider, session, database, queued work, previous-key denial and reversible containment passed"
    )


if __name__ == "__main__":
    from check_storage import main

    main(rotation=True)
