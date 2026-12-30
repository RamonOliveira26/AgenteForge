import hashlib
import json
from typing import Any, Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, HTTPException, Request
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb
from pydantic import Field

from apps.api.agents import Draft, Identifier, Name
from apps.api.campaigns import guard_publication
from apps.api.contracts import Contract
from apps.api.permissions import authorize
from packages.core.prompts import Prompt
from packages.core.runtime import Settings
from packages.storage.scope import local_scope

Connection=psycopg.Connection[dict[str,Any]]


class Publish(Contract):
    expected_revision: int=Field(ge=1)
    prompt_id: UUID
    model: Identifier
    temperature: float=Field(ge=0,le=2)
    policy: Literal["lab-readonly","lab-review"]


class Content(Contract):
    draft: Draft
    prompt: Prompt
    settings: Publish

    def digest(self) -> str:
        encoded=json.dumps(self.model_dump(mode="json"),sort_keys=True,
                           separators=(",",":"),allow_nan=False).encode()
        return hashlib.sha256(encoded).hexdigest()


class Published(Contract):
    id: UUID
    content: Content
    digest: str
    disabled: bool=False


class History(Published):
    active: bool
    runs: list[UUID]


class Target(Contract):
    version_id: UUID


class Block(Contract):
    reason: Name


def lock(conn: Connection,agent_id: UUID) -> dict[str,Any]:
    row=conn.execute("""
        SELECT draft,revision FROM agents WHERE id=%s AND state='draft' FOR UPDATE
    """,(agent_id,)).fetchone()
    if not row:
        raise HTTPException(404)
    return row


def point(conn: Connection,tenant: UUID,agent: UUID,version: UUID) -> None:
    result=conn.execute("""
        INSERT INTO agent_aliases(tenant_id,agent_id,version_id)
        SELECT tenant_id,agent_id,id FROM agent_versions v
        WHERE tenant_id=%s AND agent_id=%s AND id=%s AND NOT EXISTS (
            SELECT 1 FROM disabled_versions d WHERE d.version_id=v.id)
        ON CONFLICT(tenant_id,agent_id) DO UPDATE SET version_id=EXCLUDED.version_id
    """,(tenant,agent,version))
    if not result.rowcount:
        raise HTTPException(409)


def versions(config: Settings) -> APIRouter:
    router=APIRouter(prefix="/api/v1")

    @router.get("/agents/{agent_id}/versions")
    def history(request:Request,agent_id:UUID) -> list[History]:
        with local_scope(config) as conn:
            actor=authorize(conn,config,request,"read")
            rows=conn.execute("""
                SELECT v.id,v.content,v.digest,(d.version_id IS NOT NULL) AS disabled,
                    coalesce(a.version_id=v.id,false) AS active,
                    ARRAY(SELECT run_id FROM run_agents r WHERE r.tenant_id=v.tenant_id
                        AND r.version_id=v.id ORDER BY run_id LIMIT 50) AS runs
                FROM agent_versions v LEFT JOIN disabled_versions d
                  ON v.id=d.version_id AND v.tenant_id=d.tenant_id
                LEFT JOIN agent_aliases a ON v.agent_id=a.agent_id AND v.tenant_id=a.tenant_id
                WHERE v.tenant_id=%s AND v.agent_id=%s ORDER BY v.revision DESC LIMIT 100
            """,(actor.tenant_id,agent_id)).fetchall()
            return [History(**row) for row in rows]

    @router.post("/agents/{agent_id}/versions",status_code=201)
    def publish(request: Request,agent_id: UUID,body: Publish) -> Published:
        try:
            with local_scope(config) as conn:
                actor=authorize(conn,config,request,"publish")
                guard_publication(conn,config)
                source=lock(conn,agent_id)
                if source["revision"]!=body.expected_revision:
                    raise HTTPException(409)
                prompt=conn.execute("SELECT definition FROM prompts WHERE id=%s",
                                    (body.prompt_id,)).fetchone()
                if not prompt:
                    raise HTTPException(404)
                data=Content(draft=Draft.model_validate(source["draft"]),
                             prompt=Prompt.model_validate(prompt["definition"]),settings=body)
                kinds={"integer":"integer","text":"string","boolean":"boolean"}
                props=data.draft.input_schema.properties
                if any(k not in props or props[k].type!=kinds[t] for k,t in data.prompt.parameters.items()):
                    raise HTTPException(422)
                row=conn.execute("""
                    INSERT INTO agent_versions(tenant_id,agent_id,prompt_id,revision,content,digest)
                    VALUES (%s,%s,%s,%s,%s,%s) RETURNING id
                """,(actor.tenant_id,agent_id,body.prompt_id,body.expected_revision,
                      Jsonb(data.model_dump(mode="json")),data.digest())).fetchone()
                if not row:
                    raise HTTPException(409)
                point(conn,actor.tenant_id,agent_id,row["id"])
                return Published(id=row["id"],content=data,digest=data.digest())
        except UniqueViolation as exc:
            raise HTTPException(409) from exc

    @router.put("/agents/{agent_id}/active")
    def activate(request: Request,agent_id: UUID,body: Target) -> Target:
        with local_scope(config) as conn:
            actor=authorize(conn,config,request,"publish")
            guard_publication(conn,config)
            lock(conn,agent_id)
            point(conn,actor.tenant_id,agent_id,body.version_id)
            return body

    @router.get("/agents/{agent_id}/active")
    def active(request: Request,agent_id: UUID) -> Target:
        with local_scope(config) as conn:
            authorize(conn,config,request,"read")
            row=conn.execute("""
                SELECT a.version_id FROM agent_aliases a JOIN agents g ON a.agent_id=g.id
                WHERE a.agent_id=%s AND g.state='draft'
                AND NOT EXISTS (SELECT 1 FROM disabled_versions d WHERE d.version_id=a.version_id)
            """,(agent_id,)).fetchone()
            if not row:
                raise HTTPException(404)
            return Target(**row)

    @router.get("/agents/{agent_id}/versions/{version_id}")
    def snapshot(request: Request,agent_id: UUID,version_id: UUID) -> Published:
        with local_scope(config) as conn:
            authorize(conn,config,request,"read")
            row=conn.execute("""
                SELECT v.id,v.digest,v.content,(d.version_id IS NOT NULL) AS disabled
                FROM agent_versions v LEFT JOIN disabled_versions d ON d.version_id=v.id
                WHERE v.agent_id=%s AND v.id=%s
            """,(agent_id,version_id)).fetchone()
            if not row:
                raise HTTPException(404)
            return Published(**row)

    @router.post("/agents/{agent_id}/versions/{version_id}/disable")
    def disable(request: Request,agent_id: UUID,version_id: UUID,body: Block) -> Target:
        with local_scope(config) as conn:
            authorize(conn,config,request,"publish")
            if not conn.execute("SELECT id FROM agents WHERE id=%s FOR UPDATE",(agent_id,)).fetchone():
                raise HTTPException(404)
            if not conn.execute("""
                INSERT INTO disabled_versions(tenant_id,version_id,reason)
                SELECT tenant_id,id,%s FROM agent_versions WHERE agent_id=%s AND id=%s
                ON CONFLICT DO NOTHING
            """,(body.reason,agent_id,version_id)).rowcount:
                raise HTTPException(409)
            return Target(version_id=version_id)

    @router.get("/prompts/{prompt_id}/usage")
    def usage(request: Request,prompt_id: UUID) -> list[UUID]:
        with local_scope(config) as conn:
            authorize(conn,config,request,"read")
            return [r["id"] for r in conn.execute("""
                SELECT id FROM agent_versions WHERE prompt_id=%s ORDER BY created_at,id LIMIT 100
            """,(prompt_id,))]

    return router
