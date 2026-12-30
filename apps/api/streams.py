"""Durable polling SSE stream. Each page rechecks membership and uses a new transaction."""

import asyncio
from collections.abc import AsyncIterator
from time import monotonic
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request
from starlette.concurrency import run_in_threadpool
from starlette.responses import StreamingResponse

from apps.api.contracts import Event
from apps.api.permissions import authorize
from packages.core.runtime import Settings
from packages.storage.scope import local_scope

TERMINAL = {"succeeded", "failed", "cancelled", "expired"}


def page(config: Settings, request: Request, run_id: UUID, after: int) -> tuple[list[Event], bool]:
    with local_scope(config) as conn:
        authorize(conn, config, request, "read")
        row = conn.execute(
            """
          SELECT state,(SELECT min(sequence) FROM events WHERE run_id=r.id) AS first,
                 (SELECT max(sequence) FROM events WHERE run_id=r.id) AS last
          FROM runs r WHERE id=%s
        """,
            (run_id,),
        ).fetchone()
        if not row:
            raise HTTPException(404)
        if row["first"] and after + 1 < row["first"]:
            raise HTTPException(410)
        if after > (row["last"] or 0):
            raise HTTPException(400)
        rows = conn.execute(
            """
          SELECT run_id,sequence,occurred_at,kind FROM events WHERE run_id=%s AND sequence>%s
          ORDER BY sequence LIMIT 64
        """,
            (run_id, after),
        ).fetchall()
        items = [Event(**v) for v in rows]
        last = items[-1].sequence if items else after
        if any(item.sequence != after + index for index, item in enumerate(items, 1)):
            raise HTTPException(410)
        return items, row["state"] in TERMINAL and last >= (row["last"] or 0)


def stream_routes(config: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/v1")

    @router.get(
        "/runs/{run_id}/stream",
        response_class=StreamingResponse,
        responses={
            200: {"content": {"text/event-stream": {}}},
            410: {"description": "Cursor expired"},
        },
    )
    async def follow(
        request: Request, run_id: UUID, last_event_id: int = Header(0, ge=0, lt=2**63)
    ) -> StreamingResponse:
        first = await run_in_threadpool(page, config, request, run_id, last_event_id)

        async def events() -> AsyncIterator[str]:
            after = last_event_id
            items, terminal = first
            heartbeat = monotonic()
            while not await request.is_disconnected():
                for item in items:
                    before = monotonic()
                    yield f"id: {item.sequence}\nevent: run\ndata: {item.model_dump_json()}\n\n"
                    after = item.sequence
                    if monotonic() - before > 5:
                        yield f"event: reconnect\ndata: {after}\n\n"
                        return
                if terminal:
                    yield f"event: end\ndata: {after}\n\n"
                    return
                if monotonic() - heartbeat >= 10:
                    yield ": heartbeat\n\n"
                    heartbeat = monotonic()
                if not items:
                    await asyncio.sleep(1)
                try:
                    items, terminal = await run_in_threadpool(page, config, request, run_id, after)
                except HTTPException as err:
                    yield f"event: closed\ndata: {err.status_code}\n\n"
                    return

        return StreamingResponse(
            events(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
        )

    return router
