from hashlib import sha256
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb
from pydantic import Field

from apps.api.agents import Identifier
from apps.api.contracts import Contract
from apps.api.permissions import authorize
from packages.core.graph import Graph
from packages.core.runtime import Settings
from packages.storage.catalog import pin
from packages.storage.scope import local_scope


class DraftGraph(Contract):
    name: Identifier
    graph: Graph


class Workflow(DraftGraph):
    id: UUID
    revision: int


class Expected(Contract):
    expected_revision: int = Field(ge=1)


class EditGraph(Expected):
    graph: Graph


class Revision(Workflow):
    workflow_id: UUID
    digest: str


def workflows(config: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/v1/workflows")

    @router.post("", status_code=201)
    def create(request: Request, body: DraftGraph) -> Workflow:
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
            row = conn.execute(
                """
                SELECT id,name,revision,graph FROM workflow_drafts WHERE id=%s AND revision=%s FOR UPDATE
            """,
                (workflow_id, body.expected_revision),
            ).fetchone()
            if not row:
                raise HTTPException(409)
            draft = Workflow(**row)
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
                pin(conn,actor.tenant_id,saved["id"],{tool for node in draft.graph.nodes for tool in node.tools})
            except PermissionError as exc:
                raise HTTPException(422) from exc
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
