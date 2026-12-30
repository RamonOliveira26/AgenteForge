"""Fetch only the same authorized evidence for both incident strategies."""

from datetime import timedelta
from typing import Any

from packages.core.graph import Graph
from packages.core.investigation import Source
from packages.models.base import GenerationError
from packages.storage.usage import Connection
from packages.tools.catalog import Name, Query
from packages.tools.executor import Unavailable
from packages.tools.readers import read


def scoped_inputs(conn: Connection, run: dict[str, Any]) -> None:
    tenant = run["tenant_id"]
    workflow = run["workflow_version_id"]
    row = conn.execute(
        """
        SELECT w.name,w.graph,i.observed_at FROM workflow_versions w JOIN incidents i ON i.tenant_id=w.tenant_id
        WHERE w.tenant_id=%s AND w.id=%s AND i.incident_id=%s
    """,
        (tenant, workflow, run["incident_id"]),
    ).fetchone()
    if not row:
        raise GenerationError("policy")
    if row["name"] == "lab":
        return
    if not row["graph"]:
        raise GenerationError("policy")
    graph = Graph.model_validate(row["graph"])
    run["graph"] = graph
    for node in graph.nodes:
        if node.version and not conn.execute("""
            SELECT 1 FROM agent_versions v WHERE v.id=%s AND v.tenant_id=%s
            AND NOT EXISTS(SELECT 1 FROM disabled_versions d WHERE d.version_id=v.id)
        """,(node.version,tenant)).fetchone():
            raise GenerationError("policy")
    query = Query(
        incident_id=run["incident_id"],
        start=row["observed_at"] - timedelta(hours=1),
        end=row["observed_at"] + timedelta(hours=1),
    )
    tools: tuple[Name, ...] = ("logs", "metrics", "deployments", "procedures")
    evidence: list[Source] = []
    for tool in tools:
        agent = conn.execute(
            """
            SELECT v.content FROM agent_versions v JOIN baseline_versions b ON v.id=b.version_id
            WHERE b.workflow_id=%s AND b.tenant_id=%s AND v.tenant_id=b.tenant_id
        """,
            (workflow, tenant),
        ).fetchone()
        if not agent or tool not in agent["content"]["draft"]["tools"]:
            raise GenerationError("policy")
        if run["strategy"] == "multi":
            selected = next((n for n in graph.nodes if n.version and tool in n.tools), None)
            if not selected:
                raise GenerationError("policy")
            reviewer = conn.execute(
                """
                SELECT content FROM agent_versions v WHERE v.tenant_id=%s AND v.id=%s
                AND NOT EXISTS(SELECT 1 FROM disabled_versions d WHERE d.version_id=v.id)
            """,
                (tenant, selected.version),
            ).fetchone()
            if not reviewer or tool not in reviewer["content"]["draft"]["tools"]:
                raise GenerationError("policy")
        scope = {"evidence:read"}
        try:
            result = read(
                conn,
                tenant,
                workflow,
                tool,
                query.model_dump_json().encode(),
                user=scope,
                org=scope,
                agent=scope,
            )
        except Unavailable:
            raise GenerationError("unavailable") from None
        except (PermissionError, LookupError):
            raise GenerationError("policy") from None
        if result.cursor is not None:
            raise GenerationError("capacity")
        evidence.extend(item.source for item in result.items)
    import json
    from hashlib import sha256

    for item in evidence:
        digest = sha256(
            json.dumps(item.model_dump(mode="json"), sort_keys=True).encode()
        ).hexdigest()
        conn.execute(
            """
            INSERT INTO run_sources(tenant_id,run_id,source_id,digest)
            VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING
        """,
            (tenant, run["id"], item.id, digest),
        )
    run["sources"] = [
        item.model_dump(mode="json") for item in sorted(evidence, key=lambda s: (s.time, s.id))
    ]
