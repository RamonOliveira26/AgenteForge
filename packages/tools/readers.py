"""Project only whitelisted fields from scoped, timestamped synthetic sources."""

from uuid import UUID

from packages.core.investigation import Source
from packages.core.tracing import span
from packages.storage.catalog import resolve
from packages.storage.usage import Connection
from packages.tools.catalog import Evidence, Name, Page, Query, check

KINDS: dict[str, frozenset[str]] = {
    "logs": frozenset({"consumer_rejected", "sink_unavailable", "sink_recovered"}),
    "metrics": frozenset({"queue_depth", "cpu_spike"}),
    "deployments": frozenset({"schema_changed"}),
    "procedures": frozenset({"runbook"}),
}


def select(
    name: Name, query: Query, version: int, sources: list[Source], revoked: set[str]
) -> Page:
    if name not in KINDS or len(sources) > 10000:
        raise ValueError("Not an available reader")
    matches = sorted(
        (
            s
            for s in sources
            if s.kind in KINDS[name] and s.id not in revoked and query.start <= s.time < query.end
        ),
        key=lambda s: (s.time, s.id),
    )
    chunk = matches[query.cursor : query.cursor + query.limit]
    items = []
    for source in chunk:
        if len(source.id) > 128:
            raise ValueError("Invalid source identifier")
        value = source.value[:256] if isinstance(source.value, str) else source.value
        if isinstance(value, list):
            value = value[:60]
        excerpt = Source(id=source.id, kind=source.kind, time=source.time, value=value)
        items.append(Evidence(origin=name, revision=version, source=excerpt))
    following = query.cursor + len(items)
    return Page(items=items, cursor=following if following < len(matches) else None)


@span("tool.read")
def read(
    conn: Connection,
    tenant: UUID,
    workflow: UUID,
    name: Name,
    raw: bytes,
    *,
    user: set[str],
    org: set[str],
    agent: set[str],
) -> Page:
    cap = resolve(conn, tenant, workflow, name)
    check(cap, user=user, tenant=org, agent=agent, revoked=False)
    query = cap.validate_input(raw)
    if not isinstance(query, Query):
        raise PermissionError("Read only")
    row = conn.execute(
        """
        SELECT sources,observed_at FROM incidents WHERE tenant_id=%s AND incident_id=%s
    """,
        (tenant, query.incident_id),
    ).fetchone()
    if not row:
        raise LookupError("Unknown incident")
    if name == "procedures":
        row["sources"] = [
            {
                "kind": "runbook",
                "id": "procedure-triage-v1",
                "time": row["observed_at"],
                "value": "Compare changes and metrics with error timing. Collect more evidence before action.",
            }
        ]
    revoked = conn.execute(
        """
        SELECT source_id FROM revoked_sources WHERE tenant_id=%s AND incident_id=%s
    """,
        (tenant, query.incident_id),
    ).fetchall()
    from packages.tools.executor import Envelope, invoke
    result=invoke(Envelope(capability=cap,arguments=query.model_dump(mode="json"),
        sources=[Source.model_validate(s) for s in row["sources"]],
        revoked=[r["source_id"] for r in revoked]))
    if not isinstance(result,Page):
        raise PermissionError("Invalid reader")
    resolve(conn,tenant,workflow,name)
    return result
