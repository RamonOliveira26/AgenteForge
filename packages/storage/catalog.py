from uuid import UUID

from psycopg.types.json import Jsonb

from packages.storage.usage import Connection
from packages.tools.catalog import Capability, Registration, register


def create(conn: Connection, org: UUID, body: Registration) -> Capability:
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,61))", (str(org) + body.name,))
    prior = conn.execute(
        """
        SELECT definition FROM capabilities WHERE tenant_id=%s AND name=%s ORDER BY version DESC LIMIT 1
    """,
        (org, body.name),
    ).fetchone()
    latest = Capability.model_validate(prior["definition"]) if prior else None
    if latest and latest == register(body, latest.version):
        return latest
    item = register(body, latest.version + 1 if latest else 1)
    conn.execute(
        """
        INSERT INTO capabilities(tenant_id,name,version,definition) VALUES(%s,%s,%s,%s)
    """,
        (org, item.name, item.version, Jsonb(item.model_dump(mode="json"))),
    )
    return item


def pin(conn: Connection, org: UUID, workflow: UUID, names: set[str]) -> None:
    for name in sorted(names):
        if not conn.execute(
            """
            INSERT INTO workflow_tools(tenant_id,workflow_version_id,name,version)
            SELECT tenant_id,%s,name,version FROM (
                SELECT * FROM capabilities WHERE tenant_id=%s AND name=%s ORDER BY version DESC LIMIT 1
            ) v WHERE NOT EXISTS(SELECT 1 FROM revoked_tools d WHERE d.tenant_id=v.tenant_id
                AND d.name=v.name AND d.version=v.version)
        """,
            (workflow, org, name),
        ).rowcount:
            raise PermissionError("Capability unavailable")


def resolve(conn: Connection, org: UUID, workflow: UUID, name: str) -> Capability:
    from packages.storage.containment import paused
    if name=="ticket" and paused(conn,org,"ticket"):
        raise PermissionError("Ticket connector paused")
    row = conn.execute(
        """
        SELECT c.definition FROM workflow_tools w
        JOIN capabilities c USING (tenant_id,name,version)
        LEFT JOIN revoked_tools d USING (tenant_id,name,version)
        WHERE w.tenant_id=%s AND w.workflow_version_id=%s AND w.name=%s AND d.version IS NULL
    """,
        (org, workflow, name),
    ).fetchone()
    if not row:
        raise PermissionError("Capability unavailable")
    return Capability.model_validate(row["definition"])
