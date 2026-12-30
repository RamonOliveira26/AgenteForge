"""Explicit maintenance transactions. No HTTP access and no application grants."""

from datetime import datetime
from pathlib import Path
from uuid import UUID

from psycopg import sql

from packages.storage.usage import Connection


def policy(conn: Connection, tenant: UUID, operator: UUID) -> tuple[int, int]:
    row = conn.execute(
        """
        SELECT run_days,audit_days FROM retention_policies p
        JOIN memberships m USING(tenant_id)
        JOIN users u ON m.user_id=u.id JOIN organizations o ON o.id=m.tenant_id
        WHERE tenant_id=%s AND user_id=%s AND m.status='active' AND u.status='active'
          AND o.status='active' AND 'Admin'=ANY(m.roles) AND NOT p.hold
        FOR UPDATE OF p FOR SHARE OF m,u,o
    """,
        (tenant, operator),
    ).fetchone()
    if not row:
        raise PermissionError("Active tenant administrator and released hold required")
    return row["run_days"], row["audit_days"]


def erase(conn: Connection, tenant: UUID, run: UUID) -> None:
    """Apply an authorized tombstone, including during offline restore."""
    with conn.transaction():
        keys = (tenant, run)
        conn.execute(
            "INSERT INTO deletion_log(tenant_id,run_id) VALUES(%s,%s) ON CONFLICT DO NOTHING", keys
        )
        for table in ("checkpoint_writes", "checkpoint_blobs", "checkpoints"):
            conn.execute(
                sql.SQL(
                    "DELETE FROM forge_checkpoint.{} WHERE split_part(thread_id,':',1)=%s AND split_part(thread_id,':',2)=%s"
                ).format(sql.Identifier(table)),
                (str(tenant), str(run)),
            )
        conn.execute(
            "DELETE FROM ticket_receipts WHERE tenant_id=%s AND approval_id IN (SELECT id FROM approvals WHERE tenant_id=%s AND run_id=%s)",
            (tenant, *keys),
        )
        conn.execute(
            "DELETE FROM decision_log WHERE tenant_id=%s AND request_id IN (SELECT id FROM approvals WHERE tenant_id=%s AND run_id=%s)",
            (tenant, *keys),
        )
        conn.execute(
            """UPDATE retained_objects SET expires_at=least(expires_at,now())
            WHERE tenant_id=%s AND id IN (SELECT id FROM retained_refs WHERE tenant_id=%s AND run_id=%s)""",
            (tenant, *keys),
        )
        conn.execute(
            "DELETE FROM mutations WHERE tenant_id=%s AND response->>'id'=%s", (tenant, str(run))
        )
        for table in (
            "approvals",
            "outbox",
            "run_agents",
            "run_sources",
            "usage_entries",
            "worker_leases",
            "run_controls",
            "events",
            "reservations",
        ):
            conn.execute(
                sql.SQL("DELETE FROM {} WHERE tenant_id=%s AND run_id=%s").format(
                    sql.Identifier(table)
                ),
                keys,
            )
        conn.execute("UPDATE runs SET parent_id=NULL WHERE tenant_id=%s AND parent_id=%s", keys)
        conn.execute("DELETE FROM runs WHERE tenant_id=%s AND id=%s", keys)


def batch(
    conn: Connection,
    tenant: UUID,
    operator: UUID,
    *,
    apply: bool = False,
    limit: int = 100,
    at: datetime | None = None,
) -> list[UUID]:
    if not 1 <= limit <= 500:
        raise ValueError("Invalid batch size")
    with conn.transaction():
        days, audit = policy(conn, tenant, operator)
        stamp = conn.execute("SELECT coalesce(%s::timestamptz,now()) AS t", (at,)).fetchone()
        assert stamp
        now = stamp["t"]
        rows = conn.execute(
            """
            SELECT r.id FROM runs r WHERE r.tenant_id=%s
            AND state IN ('succeeded','failed','expired','cancelled')
            AND greatest(r.created_at,(SELECT max(occurred_at) FROM events e WHERE e.tenant_id=r.tenant_id AND e.run_id=r.id),
               (SELECT max(occurred_at) FROM audit_log a WHERE a.tenant_id=r.tenant_id AND a.target=r.id))
                 <=%s-make_interval(days=>%s)
            AND NOT EXISTS(SELECT FROM reservations b WHERE b.tenant_id=r.tenant_id AND b.run_id=r.id AND b.state IN ('pending','sent','held'))
            ORDER BY r.created_at,r.id LIMIT %s FOR UPDATE OF r SKIP LOCKED
        """,
            (tenant, now, days, limit),
        ).fetchall()
        selected = [row["id"] for row in rows]
        if apply:
            for identifier in selected:
                erase(conn, tenant, identifier)
            conn.execute(
                """DELETE FROM mutations WHERE id IN
                (SELECT id FROM mutations WHERE tenant_id=%s AND expires_at<=%s ORDER BY expires_at LIMIT %s)""",
                (tenant, now, limit),
            )
            conn.execute(
                """DELETE FROM audit_log WHERE sequence IN
                (SELECT sequence FROM audit_log WHERE tenant_id=%s AND occurred_at<=%s-make_interval(days=>%s)
                ORDER BY sequence LIMIT %s)""",
                (tenant, now, audit, limit),
            )
            conn.execute(
                """UPDATE retained_objects o SET pending=true WHERE o.tenant_id=%s AND o.id IN
                (SELECT x.id FROM retained_objects x WHERE x.tenant_id=%s AND NOT x.pending AND x.expires_at<=%s
                AND NOT EXISTS(SELECT FROM retained_refs r WHERE r.tenant_id=x.tenant_id AND r.id=x.id)
                ORDER BY x.id LIMIT %s FOR UPDATE OF x SKIP LOCKED)""",
                (tenant, tenant, now, limit),
            )
        return selected


def sweep(
    conn: Connection, tenant: UUID, operator: UUID, root: Path, *, apply: bool = False
) -> int:
    """Use a dedicated private root. Repeat after interruptions, after batch commit."""
    with conn.transaction():
        policy(conn, tenant, operator)
        objects = conn.execute(
            """SELECT id FROM retained_objects o WHERE tenant_id=%s AND pending
            AND NOT EXISTS(SELECT FROM retained_refs r WHERE r.tenant_id=o.tenant_id AND r.id=o.id)
            ORDER BY id LIMIT 100 FOR UPDATE OF o SKIP LOCKED""",
            (tenant,),
        ).fetchall()
        if apply:
            for item in objects:
                parent = root.resolve(strict=True) / str(tenant)
                file = parent / str(UUID(str(item["id"])))
                if parent.resolve() != parent or file.is_symlink():
                    raise ValueError("Unsafe object location")
                file.unlink(missing_ok=True)
                conn.execute(
                    "DELETE FROM retained_objects WHERE tenant_id=%s AND id=%s",
                    (tenant, item["id"]),
                )
        return len(objects)
