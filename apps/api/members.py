"""Session-bound membership changes. Invitation delivery stays in the lab."""
import hmac
import os
from typing import Literal, Protocol
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request, Response
from psycopg import IntegrityError
from pydantic import Field

from apps.api.auth import ORIGIN, digest, issuer
from apps.api.contracts import Contract
from apps.api.mutations import claim
from apps.api.permissions import authorize
from packages.core.policy import GRANTS
from packages.core.runtime import Settings
from packages.storage.lab import connect
from packages.storage.scope import local_scope

Role = Literal["Admin","Builder","Operator","Approver","Auditor","Viewer"]


class Workspace(Contract):
    tenant_id: UUID
    user_id: UUID
    permissions: list[str]
    profile: Literal["lab", "test", "staging", "production"]
    team_enabled: bool
    ticket_enabled: bool


class Invitation(Contract):
    subject: UUID
    roles: list[Role] = Field(min_length=1, max_length=6)
    minutes: int = Field(default=30, ge=1, le=1440)


class Change(Contract):
    roles: list[Role] = Field(min_length=1, max_length=6)
    active: bool


class Delivery(Protocol):
    def deliver(self, invite_id: UUID, token: str) -> dict[str, str]: ...


class LabDelivery:
    def deliver(self, invite_id: UUID, token: str) -> dict[str, str]:
        return {"id": str(invite_id), "local_token": token}


class Redemption(Contract):
    token: str = Field(min_length=32,max_length=128)


def handle(request: Request) -> str:
    if request.method != "GET" and request.headers.get("origin") != ORIGIN:
        raise HTTPException(403)
    session = request.cookies.get("af_session")
    if not session:
        raise HTTPException(401)
    return digest(session)


def members(config: Settings, delivery: Delivery|None) -> APIRouter:
    router = APIRouter(prefix="/api/v1")
    if not config.identity or (config.external and delivery is not None):
        raise ValueError("Invalid membership delivery profile")

    @router.get("/workspace")
    def workspace(request: Request) -> Workspace:
        with local_scope(config) as conn:
            actor = authorize(conn,config,request,"read")
            permissions = sorted({p for role in actor.roles for p in GRANTS.get(role, frozenset())})
            return Workspace(tenant_id=actor.tenant_id,user_id=actor.user_id,permissions=permissions,
                             profile=config.profile, team_enabled=config.inference=="simulation",
                             ticket_enabled=not config.external)

    @router.get("/organizations")
    def organizations(request: Request) -> list[dict[str, str]]:
        with connect(config) as conn:
            rows = conn.execute("SELECT * FROM my_tenants(%s)", (handle(request),)).fetchall()
            return [{"id": str(r["id"]), "name": r["name"]} for r in rows]

    @router.post("/organizations/{tenant_id}/select", status_code=204)
    def select(request: Request, tenant_id: UUID) -> Response:
        key = handle(request)
        with connect(config) as conn:
            updated = conn.execute("""
                UPDATE web_sessions SET selected_tenant=%s
                WHERE id=%s AND EXISTS (SELECT FROM my_tenants(%s) WHERE id=%s)
            """, (tenant_id,key,key,tenant_id))
            if updated.rowcount != 1:
                raise HTTPException(403)
        return Response(status_code=204)

    @router.post("/invitations", status_code=201)
    def invite(request: Request, body: Invitation, response: Response,
               idempotency_key: str = Header(min_length=1,max_length=128)) -> dict[str, str]:
        if delivery is None or config.external:
            raise HTTPException(403)
        handle(request)
        response.headers["Cache-Control"] = "no-store"
        with local_scope(config) as conn:
            actor = authorize(conn, config, request, "manage")
            reservation = claim(conn, actor, "invitation", idempotency_key, body)
            token = hmac.digest(bytes.fromhex(os.environ["AF_INVITE_SECRET"]),
                                reservation.id.bytes, "sha256").hex()
            if reservation.cached:
                return {"id": str(reservation.cached["id"]), "local_token": token}
            if conn.execute("SELECT 1 FROM users WHERE id=%s AND subject=%s",
                            (actor.user_id,str(body.subject))).fetchone():
                raise HTTPException(403)
            row = conn.execute("""
                INSERT INTO invitations(tenant_id, creator, subject, roles, token_hash, expires_at)
                VALUES (%s,%s,%s,%s,%s,now()+make_interval(mins=>%s)) RETURNING id
            """, (actor.tenant_id,actor.user_id,str(body.subject),body.roles,
                  digest(token),body.minutes)).fetchone()
            if not row:
                raise HTTPException(409)
            conn.execute("""
                INSERT INTO member_changes(tenant_id,actor,target,action) VALUES (%s,%s,%s,'invited')
            """, (actor.tenant_id,actor.user_id,row["id"]))
            reservation.finish(conn, {"id": str(row["id"])})
        return delivery.deliver(row["id"],token)

    @router.post("/invitations/redeem")
    def redeem(request: Request, body: Redemption) -> dict[str, UUID]:
        if config.external:
            raise HTTPException(403)
        try:
            with connect(config) as conn:
                conn.execute("SELECT set_config('agentforge.correlation_id',%s,true)",
                             (request.state.correlation,))
                row = conn.execute("SELECT redeem_invitation(%s,%s) AS tenant",
                                   (handle(request), digest(body.token))).fetchone()
                if not row or not row["tenant"]:
                    raise HTTPException(409)
                return {"tenant_id": row["tenant"]}
        except IntegrityError as exc:
            raise HTTPException(409) from exc

    @router.get("/members")
    def list_members(request: Request) -> list[dict[str, str]]:
        with local_scope(config) as conn:
            authorize(conn, config, request, "manage")
            rows = conn.execute("""
                SELECT user_id,status FROM memberships ORDER BY user_id LIMIT 100
            """).fetchall()
            return [{"id":str(r["user_id"]),"status":r["status"]} for r in rows]

    @router.put("/members/{user_id}", status_code=204)
    def change(request: Request, user_id: UUID, body: Change) -> Response:
        handle(request)
        try:
            with local_scope(config) as conn:
                actor = authorize(conn, config, request, "manage")
                if actor.user_id == user_id:
                    raise HTTPException(403)
                row = conn.execute("""
                    UPDATE memberships SET roles=%s,status=%s WHERE tenant_id=%s AND user_id=%s
                    RETURNING user_id
                """,(body.roles, "active" if body.active else "disabled",
                     actor.tenant_id,user_id)).fetchone()
                if not row:
                    raise HTTPException(404)
                conn.execute("""
                    DELETE FROM web_sessions WHERE issuer=%s AND subject IN
                    (SELECT subject FROM users WHERE id=%s AND issuer=%s)
                """, (issuer(config),user_id,issuer(config)))
                conn.execute("""
                    INSERT INTO member_changes(tenant_id,actor,target,action) VALUES (%s,%s,%s,%s)
                """, (actor.tenant_id,actor.user_id,user_id,"roles" if body.active else "disabled"))
        except IntegrityError as exc:
            raise HTTPException(409) from exc
        return Response(status_code=204)

    return router
