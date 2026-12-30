"""Maintenance-only changes. The shared application role has no write grant."""

from typing import Literal
from uuid import UUID

from packages.storage.usage import Connection

Control = Literal["admission", "ticket"]


def paused(conn: Connection, tenant: UUID, kind: Control) -> bool:
    row = conn.execute(
        """SELECT paused FROM emergency_controls WHERE tenant_id=%s AND kind=%s
         ORDER BY entry DESC LIMIT 1""",
        (tenant, kind),
    ).fetchone()
    return bool(row and row["paused"])


def switch(conn: Connection, tenant: UUID, actor: UUID, kind: Control, stop: bool) -> None:
    with conn.transaction():
        if not conn.execute(
            """
           SELECT 1 FROM memberships m JOIN users u ON u.id=m.user_id
           JOIN organizations o ON o.id=m.tenant_id
           WHERE m.tenant_id=%s AND m.user_id=%s AND 'Admin'=ANY(m.roles)
             AND m.status='active' AND u.status='active' AND o.status='active' FOR SHARE
        """,
            (tenant, actor),
        ).fetchone():
            raise PermissionError("Active administrator required")
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,14))", (str(tenant),))
        if paused(conn, tenant, kind) != stop:
            conn.execute(
                "INSERT INTO emergency_controls(tenant_id,actor,kind,paused) VALUES(%s,%s,%s,%s)",
                (tenant, actor, kind, stop),
            )
