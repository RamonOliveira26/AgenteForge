from datetime import UTC, datetime
from typing import Any

from psycopg.types.json import Jsonb

from apps.worker.gate import suspend
from apps.worker.tickets import reconcile_ticket
from packages.core.approvals import fingerprint
from packages.core.investigation import Report
from packages.core.policy import allowed
from packages.core.runtime import Settings
from packages.storage.usage import Connection
from packages.tools.catalog import Ticket


def wait_for_action(
    conn: Connection, config: Settings, run: dict[str, Any], report: Report
) -> bool:
    if not run["request_ticket"] or report.finding == "insufficient_evidence":
        return False
    args = Ticket(incident_id=run["incident_id"], operation="request_reprocessing").model_dump()
    workflow = run["workflow_version_id"]
    key = (run["tenant_id"], run["id"])
    digest = fingerprint(args, workflow, run["id"])
    status = suspend(config, *key, run["lease"], digest)
    if status != "waiting":
        raise ValueError("Unexpected approval state")
    conn.execute(
        """
        INSERT INTO approvals(tenant_id,run_id,requester,workflow_version_id,digest,args,report,risk,justification)
        VALUES(%s,%s,%s,%s,%s,%s,%s,'moderate',%s) ON CONFLICT (tenant_id,run_id) DO NOTHING
    """,
        (
            *key,
            run["requested_by"],
            workflow,
            digest,
            Jsonb(args),
            Jsonb(report.model_dump()),
            "Request a simulated ticket after reviewing cited evidence.",
        ),
    )
    return True


def resume_action(conn: Connection, config: Settings, run: dict[str, Any]) -> Report | None:
    if not run["request_ticket"]:
        return None
    key = (run["tenant_id"], run["id"])
    row = conn.execute(
        """
        SELECT * FROM approvals WHERE tenant_id=%s AND run_id=%s FOR UPDATE
    """,
        key,
    ).fetchone()
    if not row:
        return None
    result = row["status"]
    if result == "waiting":
        raise ValueError("No decision")
    if result == "approved":
        member = conn.execute(
            """
            SELECT m.roles FROM memberships m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=%s AND m.user_id=%s AND m.status='active' AND u.status='active'
            FOR SHARE OF m
        """,
            (run["tenant_id"], row["decided_by"]),
        ).fetchone()
        if (
            conn.execute("""
                SELECT 1 FROM revoked_sources WHERE tenant_id=%s AND incident_id=%s AND source_id=ANY(%s)
            """,(run["tenant_id"],run["incident_id"],row["report"]["citations"])).fetchone()
            or not member
            or not allowed(
                member["roles"],
                "approve",
                active=True,
                actor=row["decided_by"],
                requester=run["requested_by"],
            )
            or row["expires_at"] <= datetime.now(UTC)
            or row["digest"] != fingerprint(row["args"], run["workflow_version_id"], run["id"])
            or row["args"]["incident_id"] != run["incident_id"]
        ):
            result = "invalid"
            conn.execute(
                "UPDATE approvals SET status='invalid',version=version+1 WHERE id=%s", (row["id"],)
            )
            conn.execute(
                """
                INSERT INTO decision_log(tenant_id,request_id,actor,verdict) VALUES(%s,%s,%s,'invalid')
            """,
                (run["tenant_id"], row["id"], run["requested_by"]),
            )
    decision = suspend(config, *key, run["lease"], row["digest"], result)
    if decision != result:
        raise ValueError("Invalid resume")
    if decision == "approved":
        reconcile_ticket(conn, row)
    return Report.model_validate(row["report"])


def expire(config: Settings) -> None:
    from apps.api.approvals import wake
    from packages.storage.scope import local_scope

    with local_scope(config) as conn:
        rows = conn.execute("""
            SELECT a.tenant_id,a.id,a.requester,a.run_id,r.version FROM approvals a
            JOIN runs r ON r.id=a.run_id AND r.tenant_id=a.tenant_id
            WHERE a.status='waiting' AND a.expires_at<=clock_timestamp() AND r.state='waiting_approval'
            ORDER BY a.expires_at LIMIT 16 FOR UPDATE OF a,r SKIP LOCKED
        """).fetchall()
        for row in rows:
            conn.execute(
                "UPDATE approvals SET status='expired',version=version+1 WHERE id=%s", (row["id"],)
            )
            conn.execute(
                """
                INSERT INTO decision_log(tenant_id,request_id,actor,verdict) VALUES(%s,%s,%s,'expired')
            """,
                (row["tenant_id"], row["id"], row["requester"]),
            )
            wake(conn, row["tenant_id"], row["run_id"], row["version"])
