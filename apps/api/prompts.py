import json
from difflib import unified_diff
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb
from pydantic import Field

from apps.api.agents import Identifier
from apps.api.contracts import Contract, Page, Timestamp
from apps.api.permissions import authorize
from packages.core.prompts import Prompt, Scalar
from packages.core.runtime import Settings
from packages.storage.scope import local_scope


class Template(Contract):
    name: Identifier
    expected_revision: int = Field(ge=0,lt=2147483647)
    definition: Prompt


class Snapshot(Contract):
    id: UUID
    name: str
    revision: int
    definition: Prompt
    created_at: Timestamp


class PromptPage(Contract):
    items: list[Snapshot]
    next_cursor: str | None


def prompts(config: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/v1/prompts")

    @router.post("/preview")
    def preview_draft(request:Request,body:Prompt) -> dict[str,str]:
        with local_scope(config) as conn:
            authorize(conn,config,request,"edit")
            return body.render(body.example)

    @router.post("",status_code=201)
    def submit(request: Request, body: Template) -> Snapshot:
        try:
            with local_scope(config) as conn:
                actor=authorize(conn,config,request,"edit")
                row=conn.execute("""
                    INSERT INTO prompts(tenant_id,name,revision,definition)
                    SELECT %s,%s,%s,%s
                    WHERE (SELECT coalesce(max(revision),0) FROM prompts WHERE name=%s)=%s
                    RETURNING id,name,revision,definition,created_at
                """,(actor.tenant_id,body.name,body.expected_revision+1,
                      Jsonb(body.definition.model_dump()),body.name,body.expected_revision)).fetchone()
                if not row:
                    raise HTTPException(409)
                return Snapshot(**row)
        except UniqueViolation as exc:
            raise HTTPException(409) from exc

    @router.get("")
    def lookup(request: Request,q: str=Query("",max_length=80),
               parameter: str=Query("",max_length=48),cursor: str|None=Query(None,max_length=32),
               limit: int=Query(20,ge=1,le=100)) -> PromptPage:
        page=Page(limit=limit,cursor=cursor)
        with local_scope(config) as conn:
            authorize(conn,config,request,"read")
            rows=conn.execute("""
                SELECT id,name,revision,definition,created_at,sequence FROM prompts
                WHERE sequence>%s AND strpos(lower(name),lower(%s))>0
                AND (%s::text='' OR (definition->'parameters') ? %s)
                ORDER BY sequence LIMIT %s
            """,(page.after(),q,parameter,parameter,limit+1)).fetchall()
            return PromptPage(items=[Snapshot(**{k:v for k,v in row.items() if k!="sequence"})
                                     for row in rows[:limit]],
                              next_cursor=Page.encode(rows[limit-1]["sequence"]) if len(rows)>limit else None)

    @router.get("/{prompt_id}")
    def detail(request: Request,prompt_id: UUID) -> Snapshot:
        with local_scope(config) as conn:
            authorize(conn,config,request,"read")
            row=conn.execute("""
                SELECT id,name,revision,definition,created_at FROM prompts WHERE id=%s
            """,(prompt_id,)).fetchone()
            if not row:
                raise HTTPException(404)
            return Snapshot(**row)

    @router.post("/{prompt_id}/preview")
    def preview(request: Request,prompt_id: UUID,inputs: dict[str,Scalar]) -> dict[str,str]:
        prompt=detail(request,prompt_id).definition
        try:
            return prompt.render(inputs)
        except ValueError as exc:
            raise HTTPException(422) from exc

    @router.get("/{prompt_id}/diff")
    def diff(request: Request,prompt_id: UUID,previous: UUID) -> list[str]:
        def lines(key: UUID) -> list[str]:
            return json.dumps(detail(request,key).definition.model_dump(),ensure_ascii=False,
                              sort_keys=True,indent=2).splitlines()

        return list(unified_diff(lines(previous),lines(prompt_id),lineterm=""))

    return router
