from fastapi import APIRouter, HTTPException, Request

from apps.api.permissions import authorize
from packages.core.runtime import Settings
from packages.storage.catalog import create
from packages.storage.scope import local_scope
from packages.tools.catalog import Capability, Name, Registration


def tools(config: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/v1/tools")

    @router.post("", status_code=201)
    def add(request: Request, body: Registration) -> Capability:
        with local_scope(config) as conn:
            actor = authorize(conn, config, request, "manage")
            return create(conn, actor.tenant_id, body)

    @router.get("")
    def catalog(request: Request) -> list[Capability]:
        with local_scope(config) as conn:
            authorize(conn, config, request, "read")
            rows = conn.execute("""
                SELECT definition FROM capabilities c LEFT JOIN revoked_tools d USING(tenant_id,name,version)
                WHERE d.version IS NULL ORDER BY c.name,c.version DESC LIMIT 100
            """).fetchall()
            return [Capability.model_validate(row["definition"]) for row in rows]

    @router.post("/{name}/versions/{version}/revoke")
    def disable(request: Request, name: Name, version: int) -> dict[str, bool]:
        with local_scope(config) as conn:
            actor = authorize(conn, config, request, "manage")
            args = (actor.tenant_id, name, version)
            if not conn.execute(
                """
                SELECT 1 FROM capabilities WHERE tenant_id=%s AND name=%s AND version=%s
            """,
                args,
            ).fetchone():
                raise HTTPException(404)
            conn.execute(
                """
                INSERT INTO revoked_tools(tenant_id,name,version,actor) VALUES(%s,%s,%s,%s)
                ON CONFLICT DO NOTHING
            """,
                (*args, actor.user_id),
            )
            return {"revoked": True}

    return router
