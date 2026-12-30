from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request

from apps.api.contracts import Contract, Page, Timestamp
from apps.api.permissions import authorize
from packages.core.runtime import Settings
from packages.storage.scope import local_scope


class Record(Contract):
    sequence: int
    tenant_id: UUID
    actor: UUID
    action: str
    target: UUID
    result: str
    occurred_at: Timestamp
    reason: str
    correlation_id: str
    version: int


class Log(Contract):
    items: list[Record]
    next_cursor: str | None


class Redacted(Contract):
    action: str
    result: str
    reason: str
    occurred_at: Timestamp
    version: int


class Export(Contract):
    items: list[Redacted]
    next_cursor: str | None


def audit_routes(config: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/v1/audit")

    def read(request: Request, cursor: str | None, limit: int) -> Log:
        if not config.lab_oidc:
            raise HTTPException(403)
        page = Page(cursor=cursor,limit=limit)
        with local_scope(config) as conn:
            authorize(conn,config,request,"audit")
            rows = conn.execute("""
                SELECT sequence,tenant_id,actor,action,target,result,occurred_at,
                       reason,correlation_id,version
                FROM audit_log WHERE sequence>%s ORDER BY sequence LIMIT %s
            """, (page.after(), limit+1)).fetchall()
            items = [Record(**r) for r in rows[:limit]]
            return Log(items=items, next_cursor=(
                page.encode(items[-1].sequence) if len(rows)>limit else None))

    @router.get("")
    def history(request: Request, cursor: str | None = Query(None,max_length=32),
                limit: int = Query(20,ge=1,le=100)) -> Log:
        return read(request,cursor,limit)

    @router.get("/export")
    def export(request: Request, cursor: str | None = Query(None,max_length=32),
               limit: int = Query(20,ge=1,le=100)) -> Export:
        log = read(request,cursor,limit)
        return Export(items=[Redacted(action=r.action,result=r.result,reason=r.reason,
                                      occurred_at=r.occurred_at,version=r.version)
                             for r in log.items], next_cursor=log.next_cursor)

    return router
