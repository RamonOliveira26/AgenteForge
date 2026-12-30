"""Atomic, admin-only installer for the published incident showcase."""

import json
from hashlib import sha256
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from psycopg.types.json import Jsonb

from apps.api.campaigns import guard_publication
from apps.api.contracts import Contract
from apps.api.permissions import authorize
from apps.api.versions import Content, point
from apps.worker.specialists import team
from packages.core.graph import Graph
from packages.core.runtime import Settings
from packages.storage.catalog import create, pin
from packages.storage.scope import local_scope
from packages.storage.usage import Connection
from packages.tools.catalog import Registration


class Installation(Contract):
    workflow_version_id: UUID
    digest: str


def install(conn: Connection, tenant: UUID, owner: UUID) -> Installation:
    config = json.loads(Path("examples/incidents/workflow.json").read_text(encoding="utf8"))
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,87))", (str(tenant),))
    existing = conn.execute(
        """
        SELECT id AS workflow_version_id,digest FROM workflow_versions WHERE tenant_id=%s AND name=%s AND revision=1
    """,
        (tenant, config["name"]),
    ).fetchone()
    if existing:
        return Installation(**existing)
    for tool in config["tools"]:
        create(conn, tenant, Registration.model_validate(tool))
    reference = conn.execute(
        """
        SELECT v.content FROM agent_versions v JOIN baseline_versions b
            ON b.tenant_id=v.tenant_id AND b.version_id=v.id
        JOIN workflow_versions w ON b.tenant_id=w.tenant_id AND w.id=b.workflow_id
        WHERE w.name='lab' AND w.tenant_id=%s
    """,
        (tenant,),
    ).fetchone()
    if not reference:
        raise HTTPException(409)
    ids: dict[str, UUID] = {}
    for name, scopes in config["agents"].items():
        spec = Content.model_validate(reference["content"])
        content = spec.model_copy(
            update={
                "draft": spec.draft.model_copy(
                    update={"name": "Triage " + name, "tools": scopes, "max_steps": 5}
                ),
                "settings": spec.settings.model_copy(update={"policy": "lab-review"}),
            }
        )
        agent = conn.execute(
            """
            INSERT INTO agents(tenant_id,owner,draft) VALUES(%s,%s,%s) RETURNING id
        """,
            (tenant, owner, Jsonb(content.draft.model_dump(mode="json"))),
        ).fetchone()
        if not agent:
            raise HTTPException(409)
        published = conn.execute(
            """
            INSERT INTO agent_versions(tenant_id,agent_id,prompt_id,revision,content,digest)
            VALUES(%s,%s,%s,1,%s,%s) RETURNING id
        """,
            (
                tenant,
                agent["id"],
                content.settings.prompt_id,
                Jsonb(content.model_dump(mode="json")),
                content.digest(),
            ),
        ).fetchone()
        if not published:
            raise HTTPException(409)
        ids[name] = published["id"]
        point(conn, tenant, agent["id"], ids[name])
    plan = team(ids["reporter"]).model_dump(mode="json")
    for node in plan["nodes"]:
        if node["name"] in ids:
            node["version"] = str(ids[node["name"]])
            node["tools"] = config["agents"][node["name"]]
    graph = Graph.model_validate(plan)
    draft = conn.execute(
        """
        INSERT INTO workflow_drafts(tenant_id,name,graph) VALUES(%s,%s,%s) RETURNING id
    """,
        (tenant, config["name"], Jsonb(plan)),
    ).fetchone()
    if not draft:
        raise HTTPException(409)
    digest = sha256(graph.model_dump_json().encode()).hexdigest()
    result = conn.execute(
        """
        INSERT INTO workflow_versions(tenant_id,name,workflow_id,revision,graph,digest)
        VALUES (%s,%s,%s,1,%s,%s) RETURNING id AS workflow_version_id,digest
    """,
        (tenant, config["name"], draft["id"], Jsonb(plan), digest),
    ).fetchone()
    if not result:
        raise HTTPException(409)
    installation = Installation(**result)
    pin(conn, tenant, installation.workflow_version_id, {spec["name"] for spec in config["tools"]})
    conn.execute(
        "INSERT INTO baseline_versions VALUES(%s,%s,%s)",
        (tenant, installation.workflow_version_id, ids["single"]),
    )
    return installation


def showcase(config: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/v1")

    @router.post("/showcase")
    def provision(request: Request) -> Installation:
        with local_scope(config) as conn:
            actor = authorize(conn, config, request, "manage")
            guard_publication(conn,config)
            return install(conn, actor.tenant_id, actor.user_id)

    return router
