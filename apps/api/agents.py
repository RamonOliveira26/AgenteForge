"""Typed, tenant-bound draft registry. An archive preserves identifiers."""
from typing import Annotated, Literal, Self
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb
from pydantic import Field, StringConstraints, model_validator

from apps.api.contracts import Contract, Page
from apps.api.permissions import authorize
from packages.core.runtime import Settings
from packages.storage.scope import local_scope

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Identifier = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z][a-zA-Z0-9_.-]{0,63}$")]


class Property(Contract):
    type: Literal["string","integer","number","boolean"]


class TextList(Contract):
    type: Literal["array"]
    items: Literal["string"]


class Shape(Contract):
    type: Literal["object"]
    properties: dict[Identifier,Property|TextList] = Field(min_length=1,max_length=50)
    required: list[Identifier] = Field(default_factory=list,max_length=50)

    @model_validator(mode="after")
    def check_fields(self) -> Self:
        if not set(self.required).issubset(self.properties) or len(set(self.required)) != len(self.required):
            raise ValueError("Invalid required properties")
        return self


class Draft(Contract):
    name: Name
    objective: Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=2000)]
    input_schema: Shape
    output_schema: Shape
    tools: list[Identifier] = Field(default_factory=list,max_length=32)
    max_steps: int = Field(default=10,ge=1,le=100)
    max_tokens: int = Field(default=1024,ge=1,le=32768)


class Agent(Contract):
    id: UUID
    owner: UUID
    state: Literal["draft","archived"]
    revision: int
    draft: Draft


class Edit(Contract):
    draft: Draft
    expected_revision: int = Field(ge=1)


class AgentList(Contract):
    items: list[Agent]
    next_cursor: str | None


def registry(config: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/v1/agents")

    @router.post("",status_code=201)
    def create(request: Request, draft: Draft) -> Agent:
        try:
            with local_scope(config) as conn:
                person = authorize(conn,config,request,"edit")
                row = conn.execute("""
                    INSERT INTO agents(tenant_id,owner,draft) VALUES (%s,%s,%s)
                    RETURNING id,owner,draft,state,revision
                """,(person.tenant_id,person.user_id,Jsonb(draft.model_dump()))).fetchone()
                if not row:
                    raise HTTPException(409)
                return Agent(**row)
        except UniqueViolation as exc:
            raise HTTPException(409) from exc

    @router.get("")
    def search(request: Request, q: str = Query("",max_length=100), archived: bool=False,
               cursor: str|None=Query(None,max_length=32),limit: int=Query(20,ge=1,le=100)) -> AgentList:
        return find(request,q,Page(cursor=cursor,limit=limit),archived)

    def find(request: Request,q: str,page: Page,archived: bool) -> AgentList:
        with local_scope(config) as conn:
            authorize(conn,config,request,"read")
            rows = conn.execute("""
                SELECT sequence,id,owner,draft,state,revision FROM agents
                WHERE sequence>%s AND (%s OR state='draft')
                AND strpos(lower(draft->>'name'),lower(%s))>0
                ORDER BY sequence LIMIT %s
            """,(page.after(),archived,q,page.limit+1)).fetchall()
            cursor = Page.encode(rows[page.limit-1]["sequence"]) if len(rows)>page.limit else None
            return AgentList(items=[Agent(**{k:v for k,v in r.items() if k!="sequence"})
                                    for r in rows[:page.limit]], next_cursor=cursor)

    @router.get("/{agent_id}")
    def get(request: Request, agent_id: UUID) -> Agent:
        with local_scope(config) as conn:
            authorize(conn,config,request,"read")
            row = conn.execute("""
                SELECT id,owner,draft,state,revision FROM agents WHERE id=%s
            """,(agent_id,)).fetchone()
            if not row:
                raise HTTPException(404)
            return Agent(**row)

    def revise(request: Request, agent_id: UUID, expected: int, draft: Draft | None) -> Agent:
        try:
            with local_scope(config) as conn:
                authorize(conn,config,request,"edit")
                row = conn.execute("""
                    UPDATE agents SET revision=revision+1,draft=coalesce(%s,draft),state=%s
                    WHERE id=%s AND revision=%s AND state='draft'
                    RETURNING id,owner,draft,state,revision
                """,(Jsonb(draft.model_dump()) if draft else None,
                      "draft" if draft else "archived",agent_id,expected)).fetchone()
                if not row:
                    raise HTTPException(409)
                return Agent(**row)
        except UniqueViolation as exc:
            raise HTTPException(409) from exc

    @router.put("/{agent_id}")
    def update(request: Request,agent_id: UUID,body: Edit) -> Agent:
        return revise(request,agent_id,body.expected_revision,body.draft)

    @router.delete("/{agent_id}")
    def archive(request: Request,agent_id: UUID,expected_revision: int = Query(ge=1)) -> Agent:
        return revise(request,agent_id,expected_revision,None)

    return router
