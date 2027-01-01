"""Exercise encrypted backup and restore against a separate disposable Compose project."""

import base64
import json
import os
import secrets
import subprocess
from collections.abc import Callable
from datetime import UTC, datetime
from hashlib import sha256
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from uuid import UUID

from backup import pack, unpack
from lab import setup
from tracking import atomic


def recovery_compose(destination: Path) -> None:
    """Prepare a private service subset, retaining the original Compose substitutions."""
    spec = import_module("yaml").safe_load(Path("compose.yaml").read_text(encoding="utf8"))
    roles = ("db", "queue", "migrate", "worker", "readers", "tickets")
    services = {role: spec["services"][role] for role in roles}
    services["worker"]["environment"] = {
        **services["worker"]["environment"],
        "AF_METRICS_SERVICE": "worker",
        "AF_METRICS_POD_IP": "127.0.0.1",
    }
    networks = {key: spec["networks"][key] for key in ("lab", "evidence", "actions")}
    if not all(net.get("internal") is True for net in networks.values()):
        raise ValueError("Recovery requires internal networks")
    # A second project cannot depend on spare Docker default address pools.
    # Keep the three boundaries separate. Docker refuses overlapping assignments.
    group = f"10.{secrets.randbelow(254) + 1}.{secrets.randbelow(256)}"
    for index, network in enumerate(networks.values()):
        network["ipam"] = {"config": [{"subnet": f"{group}.{index * 16}/28"}]}
    for service in services.values():
        if (
            service.get("ports")
            or not service.get("networks")
            or set(service["networks"]) - set(networks)
        ):
            raise ValueError("Unexpected recovery endpoint")
    destination.write_text(
        json.dumps({"services": services, "networks": networks, "volumes": spec["volumes"]}),
        encoding="utf8",
    )


SQLITE_COPY = """
import base64,sqlite3
from contextlib import closing
with closing(sqlite3.connect("file:/tickets/state.db?mode=ro",uri=True)) as src, closing(sqlite3.connect(":memory:")) as dst:
    src.backup(dst)
    assert dst.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
    print(base64.b64encode(dst.serialize()).decode())
"""
SQLITE_RESTORE = """
from pathlib import Path
import sqlite3,sys
assert not Path("/tickets/state.db").exists()
with sqlite3.connect(":memory:") as src,sqlite3.connect("/tickets/state.db") as dst:
    src.deserialize(sys.stdin.buffer.read())
    src.backup(dst)
    assert dst.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
    assert dst.execute("SELECT count(*) FROM actions WHERE action='create'").fetchone()[0]==1
"""
JOURNAL = """
import psycopg,os,json
with psycopg.connect(os.environ['AF_DATABASE_URL']) as c:
    c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
    memberships=c.execute("SELECT tenant_id,user_id,status,roles FROM memberships ORDER BY tenant_id,user_id").fetchall()
    users=c.execute("SELECT id,status FROM users ORDER BY id").fetchall()
    removals=c.execute("SELECT tenant_id,run_id FROM deletion_log").fetchall()
    orgs=c.execute("SELECT id,status FROM organizations ORDER BY id").fetchall()
    print(json.dumps(dict(members=memberships,users=users,orgs=orgs,removals=removals),default=str))
"""
REAPPLY = """
import json,os,sys,psycopg
from psycopg.rows import dict_row
from psycopg import sql
from uuid import UUID
from packages.storage.retention import erase
journal=json.load(sys.stdin)
with psycopg.connect(os.environ['AF_DATABASE_URL'],row_factory=dict_row) as c:
    c.execute(sql.SQL("ALTER ROLE forge_app PASSWORD {}").format(sql.Literal(os.environ["AF_RUNTIME_PASSWORD"])))
    c.execute("DELETE FROM login_attempts")
    c.execute("DELETE FROM web_sessions")
    c.execute("DELETE FROM invitations WHERE accepted_at IS NULL")
    expected={(UUID(t),UUID(u)):(state,set(roles)) for t,u,state,roles in journal["members"]}
    for row in c.execute("SELECT * FROM memberships").fetchall():
        key=(row["tenant_id"],row["user_id"])
        status,roles=expected.get(key,("disabled",set()))
        allowed=sorted(set(row["roles"])&roles)
        if row["status"]!="active" or not allowed:
            status="disabled"
        c.execute("UPDATE memberships SET status=%s,roles=%s WHERE tenant_id=%s AND user_id=%s",(status,allowed or row["roles"],*key))
    for table,name in [('organizations','orgs'),('users','users')]:
        active=[UUID(k) for k,s in journal[name] if s=='active']
        c.execute(sql.SQL("UPDATE {} SET status='disabled' WHERE NOT(id=ANY(%s::uuid[]))").format(sql.Identifier(table)),(active,))
    for tenant,run in journal["removals"]:
        erase(c,UUID(tenant),UUID(run))
    c.execute("UPDATE outbox SET sent_at=NULL WHERE complete_at IS NULL")
"""


def recover(
    source: Callable[..., str],
    sql: Callable[[str], str],
    paused: str,
    done: str,
    deleted: str,
    queued: str,
    cancelled: str,
) -> None:
    assert os.getenv("AF_PROFILE", "lab") == "lab"
    for value in (paused, done, deleted, queued, cancelled):
        UUID(value)
    source("stop", "api", "worker")
    assert sql("SELECT count(*) FROM worker_leases WHERE expires_at>clock_timestamp()") == "0"
    marker = sql("SELECT extract(epoch FROM clock_timestamp())")
    sql(f"CREATE TABLE recovery_marker(t numeric); INSERT INTO recovery_marker VALUES({marker})")
    issued = datetime.now(UTC)
    archive = base64.b64decode(
        source(
            "exec",
            "-T",
            "db",
            "sh",
            "-ec",
            "pg_dump -U forge -Fc --exclude-table-data=web_sessions --exclude-table-data=login_attempts -f /tmp/forge.dump forge && base64 /tmp/forge.dump",
        )
    )
    tickets = base64.b64decode(source("exec", "-T", "tickets", "python", "-c", SQLITE_COPY))
    # Synthetic changes after the backup. Preserve the source throughout restoration.
    reviewer = UUID(sql("SELECT user_id FROM memberships WHERE 'Approver'=ANY(roles) LIMIT 1"))
    source(
        "run",
        "--rm",
        "-T",
        "migrate",
        "python",
        "-c",
        """
from packages.storage.retention import erase
import os,sys,psycopg
from psycopg.rows import dict_row
from uuid import UUID
with psycopg.connect(os.environ['AF_DATABASE_URL'],row_factory=dict_row) as conn:
    conn.execute("UPDATE memberships SET status='disabled' WHERE user_id=%s",(UUID(sys.argv[1]),))
    org=conn.execute("SELECT id FROM organizations WHERE name='Aurora'").fetchone()['id']
    erase(conn,org,UUID(sys.argv[2]))
""",
        str(reviewer),
        deleted,
    )
    journal = source("run", "--rm", "-T", "migrate", "python", "-c", JOURNAL).encode()
    source("stop", "queue")
    assert "queue" not in source("ps", "--services", "--status", "running").splitlines()
    before = f"SELECT count(*) FROM usage_entries WHERE run_id IN ('{done}','{paused}')"
    historical_usage = sql(before)
    assert int(historical_usage) > 0
    user_count = sql("SELECT count(*) FROM users")
    last = float(sql("SELECT extract(epoch FROM clock_timestamp())"))
    with TemporaryDirectory() as folder:
        root = Path(folder)
        key = secrets.token_bytes(32)
        bundle = pack(
            root, key, {"database": archive, "tickets": tickets, "journal": journal}, issued
        )
        trial = "af-restore-" + secrets.token_hex(8)
        path = root / "isolated.env"
        compose = root / "restore.json"
        recovery_compose(compose)
        setup(path)
        env = {
            k: v
            for k, v in os.environ.items()
            if k
            not in {
                "DB_PASSWORD",
                "QUEUE_PASSWORD",
                "APP_PASSWORD",
                "COMPOSE_PROFILES",
                "COMPOSE_FILE",
                "COMPOSE_PROJECT_NAME",
            }
        }

        def target(*args: str, content: bytes = b"") -> str:
            cmd = [
                "docker",
                "compose",
                "--env-file",
                str(path),
                "-p",
                trial,
                "--project-directory",
                str(Path.cwd()),
                "-f",
                str(compose),
                *args,
            ]
            result = subprocess.run(
                cmd, input=content, stdout=subprocess.PIPE, check=True, env=env, timeout=240
            )
            return result.stdout.decode().strip()

        def query(value: str) -> str:
            return target(
                "exec",
                "-T",
                "db",
                "psql",
                "-U",
                "forge",
                "-XAtq",
                "-v",
                "ON_ERROR_STOP=1",
                "-c",
                value,
            )

        started = monotonic()
        try:
            _, parts = unpack(bundle, key)
            config = json.loads(target("--profile", "maintenance", "config", "--format", "json"))
            for item in ("db", "queue", "migrate", "worker", "tickets", "readers"):
                spec = config["services"][item]
                assert not spec.get("ports") and spec["networks"]
                assert all(config["networks"][net].get("internal") for net in spec["networks"])
            target("up", "-d", "--wait", "db", "queue")
            assert query("SELECT to_regclass('public.runs') IS NULL") == "t"
            query(
                "CREATE ROLE forge_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS"
            )
            target(
                "exec",
                "-T",
                "db",
                "pg_restore",
                "-U",
                "forge",
                "--exit-on-error",
                "--single-transaction",
                "-d",
                "forge",
                content=parts["database"],
            )
            target(
                "run",
                "--rm",
                "--no-deps",
                "-T",
                "tickets",
                "python",
                "-c",
                SQLITE_RESTORE,
                content=parts["tickets"],
            )
            target(
                "run",
                "--rm",
                "--no-deps",
                "-T",
                "migrate",
                "python",
                "-c",
                REAPPLY,
                content=parts["journal"],
            )
            recovered = query("SELECT t FROM recovery_marker")
            assert recovered == marker and query("SELECT count(*) FROM users") == user_count
            assert (
                query(
                    f"SELECT count(*) FROM memberships WHERE user_id='{reviewer}' AND status='active'"
                )
                == "0"
            )
            assert query(f"SELECT count(*) FROM runs WHERE id='{deleted}'") == "0"
            assert query("SELECT count(*) FROM web_sessions") == "0"
            assert target("exec", "-T", "queue", "redis-cli", "dbsize") == "0"
            target("up", "-d", "--wait", "tickets", "readers", "worker")
            deadline = monotonic() + 120
            while query(f"SELECT state FROM runs WHERE id='{queued}'") != "succeeded":
                if monotonic() > deadline:
                    raise TimeoutError("Outbox restore")
                sleep(2)
            assert query(f"SELECT state FROM runs WHERE id='{paused}'") == "waiting_approval"
            assert query(f"SELECT state FROM runs WHERE id='{done}'") == "succeeded"
            assert query(f"SELECT state FROM runs WHERE id='{cancelled}'") == "cancelled"
            assert query(f"SELECT count(*) FROM usage_entries WHERE run_id='{cancelled}'") == "0"
            assert query(before) == historical_usage
            assert (
                query(f"SELECT count(DISTINCT attempt) FROM usage_entries WHERE run_id='{queued}'")
                == "1"
            )
            assert (
                query(f"SELECT count(*) FROM events WHERE run_id='{queued}' AND kind='report'")
                == "1"
            )
            assert (
                query(
                    f"SELECT count(*) FROM reservations WHERE run_id IN ('{done}','{paused}','{cancelled}','{queued}') AND paid"
                )
                == "0"
            )
            assert (
                query(
                    f"SELECT count(*) FROM outbox WHERE run_id IN ('{cancelled}','{queued}') AND complete_at IS NULL"
                )
                == "0"
            )
            max_age = float(
                query(f"""
                WITH waited AS (
                  SELECT r.id, extract(epoch FROM min(e.occurred_at)-r.created_at) AS age
                  FROM runs r JOIN events e ON e.run_id=r.id AND e.tenant_id=r.tenant_id
                  WHERE r.id IN ('{queued}','{done}','{cancelled}','{paused}')
                    AND e.kind IN ('running','cancelled') GROUP BY r.id, r.created_at
                )
                SELECT max(age) FROM waited HAVING count(*)=4 AND min(age)>=0
            """)
            )
            metrics = target(
                "exec",
                "-T",
                "worker",
                "python",
                "-c",
                "from urllib.request import urlopen; print(urlopen('http://127.0.0.1:9411/metrics',timeout=5).read().decode())",
            )
            assert 'af_execution_seconds_count{outcome="succeeded"} 1.0' in metrics
            assert query("SELECT count(*) FROM ticket_receipts") == "1"
            assert query("SELECT count(*) FROM events WHERE kind='report'") == "2"
            assert query("SELECT count(*) FROM approvals WHERE status='waiting'") == "1"
            assert sql(f"SELECT state FROM runs WHERE id='{queued}'") == "queued"
            restored = target(
                "exec",
                "-T",
                "tickets",
                "python",
                "-c",
                "import sqlite3;print(sqlite3.connect('/tickets/state.db').execute('SELECT receipt FROM tickets').fetchone()[0])",
            )
            assert restored == query("SELECT receipt FROM ticket_receipts")
            elapsed = monotonic() - started
            gap = last - float(recovered)
            proof = {
                "at": datetime.now(UTC).isoformat(),
                "profile": "lab",
                "duration_s": elapsed,
                "gap_s": gap,
                "encrypted_sha256": sha256(bundle.read_bytes()).hexdigest(),
                "ticket_count": 1,
                "revoked": True,
                "pending_preserved": True,
                "max_queue_age_s": max_age,
                "source_queue_stopped": True,
                "worker_success_metric": True,
                "cancelled_preserved": True,
                "paid_reservations": 0,
                "historical_entries": int(historical_usage),
                "deletion_replayed": True,
                "source_intact": True,
            }
            atomic(Path(".agentforge/evidence/095/continuity.json"), proof)
            assert 0 <= gap <= 900 and elapsed <= 1800
            print("Recovery passed", json.dumps(proof))
        finally:
            target("down", "--volumes")


if __name__ == "__main__":
    from check_storage import main

    main(approval=True, recovery=True)
