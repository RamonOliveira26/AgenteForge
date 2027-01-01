from hashlib import sha256
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb
from pydantic import Field

from apps.api.agents import Identifier
from apps.api.campaigns import guard_publication
from apps.api.contracts import Contract
from apps.api.permissions import authorize
from packages.core.execution import Payload, compile_plan
from packages.core.graph import Graph, Node
from packages.core.runtime import Settings
from packages.storage.catalog import pin
from packages.storage.scope import local_scope


class DraftGraph(Contract):
    name: Identifier
    graph: Graph


class Workflow(DraftGraph):
    id: UUID
    revision: int


class Simulation(Contract):
    steps: list[str]
    permissions: list[str]


class Expected(Contract):
    expected_revision: int = Field(ge=1)


class EditGraph(Expected):
    graph: Graph


class Revision(Workflow):
    workflow_id: UUID
    digest: str


def workflows(config: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/v1/workflows")

    @router.get("")
    def listing(request:Request) -> list[Workflow]:
        with local_scope(config) as conn:
            authorize(conn,config,request,"read")
            return [Workflow(**row) for row in conn.execute("""
                SELECT id,name,graph,revision FROM workflow_drafts ORDER BY name,id LIMIT 100
            """)]

    @router.post("/simulate")
    def simulate(request:Request,body:DraftGraph) -> Simulation:
        if config.external and body.graph.request_ticket:
            raise HTTPException(409)
        with local_scope(config) as conn:
            authorize(conn,config,request,"edit")
            for node in body.graph.nodes:
                if node.version:
                    version=conn.execute("""
                        SELECT v.content FROM agent_versions v JOIN agents a ON v.agent_id=a.id
                        WHERE v.id=%s AND a.state='draft' AND NOT EXISTS
                        (SELECT 1 FROM disabled_versions d WHERE d.version_id=v.id)
                    """,(node.version,)).fetchone()
                    if not version or not set(node.tools)<=set(version["content"]["draft"]["tools"]):
                        raise HTTPException(422)
                if node.kind=="join" and sum(e.target==node.name for e in body.graph.edges)<2:
                    raise HTTPException(422)
            def exercise(node:Node,inputs:list[Payload],index:int) -> Payload:
                return {"finding":"schema_mismatch","node":node.name}
            try:
                result=compile_plan(body.graph,exercise)({"sources":[]})
            except ValueError as error:
                raise HTTPException(422) from error
            tools={tool for node in body.graph.nodes for tool in node.tools}
            scopes=["evidence:read"] if tools else []
            if body.graph.request_ticket:
                scopes.append("ticket:write")
            return Simulation(steps=[name for name,data in result["steps"].items() if not data["skipped"]],permissions=scopes)

    @router.post("", status_code=201)
    def create(request: Request, body: DraftGraph) -> Workflow:
        if config.external and body.graph.request_ticket:
            raise HTTPException(409)
        if body.name.lower() == "lab":
            raise HTTPException(409)
        try:
            with local_scope(config) as conn:
                actor = authorize(conn, config, request, "edit")
                row = conn.execute(
                    """
                    INSERT INTO workflow_drafts(tenant_id,name,graph) VALUES(%s,%s,%s)
                    RETURNING id,name,revision,graph
                """,
                    (actor.tenant_id, body.name, Jsonb(body.graph.model_dump(mode="json"))),
                ).fetchone()
                if not row:
                    raise HTTPException(409)
                return Workflow(**row)
        except UniqueViolation:
            raise HTTPException(409) from None

    @router.put("/{workflow_id}")
    def update(request: Request, workflow_id: UUID, body: EditGraph) -> Workflow:
        if config.external and body.graph.request_ticket:
            raise HTTPException(409)
        with local_scope(config) as conn:
            authorize(conn, config, request, "edit")
            row = conn.execute(
                """
                UPDATE workflow_drafts SET revision=revision+1,graph=%s
                WHERE id=%s AND revision=%s RETURNING id,name,revision,graph
            """,
                (Jsonb(body.graph.model_dump(mode="json")), workflow_id, body.expected_revision),
            ).fetchone()
            if not row:
                raise HTTPException(409)
            return Workflow(**row)

    @router.post("/{workflow_id}/versions", status_code=201)
    def publish(request: Request, workflow_id: UUID, body: Expected) -> Revision:
        with local_scope(config) as conn:
            actor = authorize(conn, config, request, "publish")
            guard_publication(conn,config)
            row = conn.execute(
                """
                SELECT id,name,revision,graph FROM workflow_drafts WHERE id=%s AND revision=%s FOR UPDATE
            """,
                (workflow_id, body.expected_revision),
            ).fetchone()
            if not row:
                raise HTTPException(409)
            draft = Workflow(**row)
            if any(n.kind=='join' and sum(e.target==n.name for e in draft.graph.edges)<2 for n in draft.graph.nodes):
                raise HTTPException(422)
            for node in draft.graph.nodes:
                if not node.version:
                    continue
                agent = conn.execute(
                    """
                    SELECT v.content FROM agent_versions v JOIN agents a ON a.id=v.agent_id
                    WHERE v.id=%s AND a.state='draft'
                    AND NOT EXISTS (SELECT 1 FROM disabled_versions d WHERE d.version_id=v.id)
                    FOR UPDATE OF a
                """,
                    (node.version,),
                ).fetchone()
                if not agent or not set(node.tools) <= set(agent["content"]["draft"]["tools"]):
                    raise HTTPException(422)
            digest = sha256(draft.graph.model_dump_json().encode()).hexdigest()
            saved = conn.execute(
                """
                INSERT INTO workflow_versions(tenant_id,workflow_id,name,revision,graph,digest)
                VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING
                RETURNING id,name,workflow_id,revision,graph,digest
            """,
                (
                    actor.tenant_id,
                    workflow_id,
                    draft.name,
                    draft.revision,
                    Jsonb(row["graph"]),
                    digest,
                ),
            ).fetchone()
            if not saved:
                raise HTTPException(409)
            try:
                required:set[str]={tool for node in draft.graph.nodes for tool in node.tools}
                if config.external and draft.graph.request_ticket:
                    raise HTTPException(409)
                if draft.graph.request_ticket:
                    required.add("ticket")
                pin(conn,actor.tenant_id,saved["id"],required)
            except PermissionError as exc:
                raise HTTPException(422) from exc
            # Only the validated incident topology is bound to the local runtime.
            names={n.name:n for n in draft.graph.nodes}
            layout={n.name:n.kind for n in draft.graph.nodes}
            required_layout={"coordinator":"source","logs":"agent","metrics":"agent","join_reviews":"join","reporter":"review"}
            if layout==required_layout and all(e.condition=="always" for e in draft.graph.edges) and (
                {"logs","deployments","procedures"}<=set(names["logs"].tools)
                and "metrics" in names["metrics"].tools
            ):
                conn.execute("""
                    INSERT INTO baseline_versions(tenant_id,workflow_id,version_id)
                    SELECT b.tenant_id,%s,b.version_id FROM baseline_versions b JOIN workflow_versions w
                    ON b.tenant_id=w.tenant_id AND b.workflow_id=w.id
                    WHERE w.tenant_id=%s AND w.name=%s AND w.revision=1
                """,(saved["id"],actor.tenant_id,"investigation" if config.external else "triage-v1"))
            return Revision(**saved)

    @router.get("/{workflow_id}/versions/{version_id}")
    def version(request: Request, workflow_id: UUID, version_id: UUID) -> Revision:
        with local_scope(config) as conn:
            authorize(conn, config, request, "read")
            row = conn.execute(
                """
                SELECT id,name,workflow_id,revision,graph,digest FROM workflow_versions
                WHERE workflow_id=%s AND id=%s
            """,
                (workflow_id, version_id),
            ).fetchone()
            if not row:
                raise HTTPException(404)
            return Revision(**row)

    return router
